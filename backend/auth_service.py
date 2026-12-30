# -*- coding: utf-8 -*-
"""
独立账密登录认证与菜单粒度权限引擎（唯一数据源：qrzd_stats_dashboard_user）

- 密码采用 PBKDF2-HMAC-SHA256（200,000 次迭代 + 16 字节随机盐），恒定时间比对；
- 权限模型基于权威 MENU_CATALOG（19 个菜单键，含用户管理 users）与 is_superadmin；
- Token：base64url(payload).hmac_sha256[:32]，保留 12h TTL、30min 宽限期续签、jti 吊销、pw_fp 改密踢下线；
- 登录防爆破：双维度 (ip, username) 与 ip 滑动窗口有界 LRU 限流；
- CLI 初始化首个超管：
    python auth_service.py init-admin --username <user> --name <display_name> [--password <pw>] [--reset-password]
"""
import argparse
import base64
from collections import OrderedDict
import getpass
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time

from env_loader import load_dotenv_once

load_dotenv_once()

# 运行环境（prod 下强校验密钥，fail-closed）
QRZD_ENV = os.environ.get("QRZD_ENV", "prod").strip().lower()
_IS_DEV_OR_TEST = QRZD_ENV in ("dev", "test")

# token 有效期（12 小时）；到期前前端自动调用 /api/auth/refresh 续签
TOKEN_TTL_SECONDS = 12 * 3600
# token 过期后仍允许续签的宽限期（30 分钟）
TOKEN_REFRESH_GRACE_SECONDS = 1800
_LEGACY_DEFAULT_SECRET = "qrzd-ops-center-dev-secret-change-me"
_RAW_TOKEN_SECRET = os.environ.get("QRZD_TOKEN_SECRET", "").strip()
if _IS_DEV_OR_TEST:
    TOKEN_SECRET = _RAW_TOKEN_SECRET or "test-only-token-secret-do-not-use-in-prod-012345"
else:
    if (not _RAW_TOKEN_SECRET) or _RAW_TOKEN_SECRET == _LEGACY_DEFAULT_SECRET or len(_RAW_TOKEN_SECRET) < 32:
        raise RuntimeError(
            "安全配置缺失：生产环境必须配置长度 >= 32 的环境变量 QRZD_TOKEN_SECRET"
        )
    if len(set(_RAW_TOKEN_SECRET)) < 12:
        raise RuntimeError(
            "安全配置过弱：生产环境 QRZD_TOKEN_SECRET 字符多样性不足（需至少 12 种不同字符）"
        )
    TOKEN_SECRET = _RAW_TOKEN_SECRET

USER_TABLE = "qrzd_stats_dashboard_user"
PBKDF2_ITERATIONS = 200_000
_DUMMY_SALT = "00" * 16
_DUMMY_HASH = hashlib.pbkdf2_hmac("sha256", b"qrzd-dummy-timing-guard", bytes.fromhex(_DUMMY_SALT), PBKDF2_ITERATIONS).hex()
USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")
MIN_PASSWORD_LEN = 8
MAX_PASSWORD_LEN = 64

# 认证失败原因（供登录接口映射 HTTP 状态码/提示）
AUTH_OK = "ok"
AUTH_INVALID = "invalid"            # 账号或密码错误
AUTH_DISABLED = "disabled"          # 账号被禁用
AUTH_UNAVAILABLE = "unavailable"    # 认证服务暂不可用（数据库异常）


class AuthUnavailableError(RuntimeError):
    """Token 复核期间数据库暂不可用（映射 HTTP 503，避免误踢全站用户）。"""

# 权威菜单目录（20 个菜单键，沿用线上 App.vue 菜单名称）
MENU_CATALOG = [
    {"key": "dashboard", "label": "运营概览", "group": "analytics", "group_label": "数据分析"},
    {"key": "business", "label": "经营分析", "group": "analytics", "group_label": "数据分析"},
    {"key": "annual", "label": "年度对比", "group": "analytics", "group_label": "数据分析"},
    {"key": "product", "label": "商品分析", "group": "analytics", "group_label": "数据分析"},
    {"key": "own_magazines", "label": "自研杂志", "group": "analytics", "group_label": "数据分析"},
    {"key": "user", "label": "订阅用户", "group": "analytics", "group_label": "数据分析"},
    {"key": "region", "label": "区域分析", "group": "analytics", "group_label": "数据分析"},
    {"key": "channel", "label": "渠道与退款", "group": "analytics", "group_label": "数据分析"},
    {"key": "subscription", "label": "期满续订", "group": "analytics", "group_label": "数据分析"},
    {"key": "pay", "label": "支付转化", "group": "analytics", "group_label": "数据分析"},
    {"key": "school", "label": "学校分析", "group": "analytics", "group_label": "数据分析"},
    {"key": "targets", "label": "目标与预警", "group": "analytics", "group_label": "数据分析"},
    {"key": "silent_merchants", "label": "沉默商户", "group": "analytics", "group_label": "数据分析"},
    {"key": "screen", "label": "监控大屏", "group": "analytics", "group_label": "数据分析"},
    {"key": "platform", "label": "运维与审计", "group": "ops", "group_label": "平台运维"},
    {"key": "users", "label": "账号与权限", "group": "ops", "group_label": "平台运维"},
    {"key": "tax", "label": "税局报送", "group": "reports", "group_label": "报表与导出"},
    {"key": "detail", "label": "商户明细对账", "group": "reports", "group_label": "报表与导出"},
    {"key": "finance", "label": "财务对账导出", "group": "reports", "group_label": "报表与导出"},
    {"key": "reconciliation", "label": "资金对账中心", "group": "reports", "group_label": "报表与导出"},
]

ALL_MENU_KEYS = [m["key"] for m in MENU_CATALOG]
_MENU_KEY_SET = set(ALL_MENU_KEYS)
REPORT_MENU_KEYS = ("tax", "detail", "finance", "reconciliation")
_OPS_PRESET_KEYS = [m["key"] for m in MENU_CATALOG if m["key"] not in (*REPORT_MENU_KEYS, "users")]
_FINANCE_PRESET_KEYS = list(REPORT_MENU_KEYS)
_READONLY_PRESET_KEYS = ["dashboard", "business", "annual", "screen"]

MENU_PRESETS = [
    {"key": "ops", "label": "运营预设", "pages": _OPS_PRESET_KEYS},
    {"key": "finance", "label": "财务预设", "pages": _FINANCE_PRESET_KEYS},
    {"key": "readonly", "label": "管理层看板", "pages": _READONLY_PRESET_KEYS},
]

# 兼容角色标签（仅用于审计日志与展示兼容；鉴权一律以 is_superadmin / pages 为准）
ROLE_LABELS = {"admin": "超级管理员", "user": "已授权用户"}

# 独立用户表状态与权限缓存：username(lower) -> (expire_ts, row|None)（TTL 30s，变更立即失效）
_USER_CACHE = OrderedDict()
_USER_CACHE_LOCK = threading.Lock()
USER_CACHE_TTL = 30
USER_CACHE_MAX = 1024

# 登录防爆破：双维度 (ip, username) 与纯 ip 滑动窗口 + 有界 LRU
_LOGIN_FAILS = OrderedDict()
_LOGIN_IP_FAILS = OrderedDict()
_LOGIN_FAILS_LOCK = threading.Lock()
LOGIN_FAIL_WINDOW_SECONDS = 300
LOGIN_FAIL_MAX = 10
LOGIN_IP_FAIL_MAX = 50
LOGIN_FAIL_MAX_KEYS = 4096

# Token jti 吊销黑名单（内存热缓存 + MySQL 持久化）
_REVOKED_JTIS = OrderedDict()
_REVOKED_NEG_CACHE = OrderedDict()
_REVOKED_LOCK = threading.Lock()
REVOKED_MAX_KEYS = 8192
REVOKED_NEG_TTL = 60
REVOKED_NEG_MAX = 4096
REVOKED_TABLE = "qrzd_revoked_jti"

_CREATE_USER_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS `qrzd_stats_dashboard_user` (
  `id`               BIGINT(20) UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `username`         VARCHAR(64)         NOT NULL COMMENT '登录账号（唯一，字母/数字/._-）',
  `display_name`     VARCHAR(64)         NOT NULL DEFAULT '' COMMENT '显示姓名',
  `password_salt`    VARCHAR(64)         NOT NULL COMMENT 'PBKDF2 十六进制随机盐（16B -> 32 hex）',
  `password_hash`    VARCHAR(128)        NOT NULL COMMENT 'PBKDF2-SHA256 哈希（32B -> 64 hex）',
  `is_superadmin`    TINYINT(1)          NOT NULL DEFAULT 0 COMMENT '是否超级管理员（1=拥有全部菜单与用户管理权限）',
  `status`           TINYINT(1)          NOT NULL DEFAULT 1 COMMENT '账号状态（1=启用，0=禁用）',
  `menu_permissions` TEXT                NULL COMMENT '菜单权限键 JSON 数组，如 ["dashboard","business"]',
  `remark`           VARCHAR(255)        NOT NULL DEFAULT '' COMMENT '备注/部门说明',
  `last_login_at`    DATETIME            NULL DEFAULT NULL COMMENT '最近登录时间',
  `created_by`       VARCHAR(64)         NOT NULL DEFAULT '' COMMENT '创建人账号',
  `updated_by`       VARCHAR(64)         NOT NULL DEFAULT '' COMMENT '最后修改人账号',
  `created_at`       DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`       DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_qrzd_stats_dashboard_user_username` (`username`),
  KEY `idx_qrzd_stats_dashboard_user_status` (`status`, `is_superadmin`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营看板独立用户与菜单权限表'
"""


def _safe_compare(a, b) -> bool:
    """恒定时间字符串比较：两端统一转 UTF-8 bytes，避免非 ASCII 输入触发 TypeError。"""
    try:
        return hmac.compare_digest(str(a or "").encode("utf-8"), str(b or "").encode("utf-8"))
    except Exception:
        return False


def hash_password(plain: str, salt: str = None):
    """PBKDF2-HMAC-SHA256（200,000 次迭代 + 16 字节随机盐）。返回 (salt_hex, hash_hex)。"""
    salt_hex = (salt or os.urandom(16).hex()).strip().lower()
    salt_bytes = bytes.fromhex(salt_hex)
    digest = hashlib.pbkdf2_hmac(
        "sha256", str(plain).encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS
    ).hex()
    return salt_hex, digest


def verify_password(plain: str, salt: str, expected_hash: str) -> bool:
    """恒定时间校验 PBKDF2-HMAC-SHA256 密码哈希。"""
    if not plain or not salt or not expected_hash:
        return False
    if len(str(plain)) > MAX_PASSWORD_LEN:
        return False
    try:
        _s, calc = hash_password(plain, salt)
    except Exception:
        return False
    return _safe_compare(calc.lower(), str(expected_hash).strip().lower())


def _password_fingerprint(stored_hash: str) -> str:
    """密码哈希指纹：写入 token，密码重置或修改后旧 token 自动失效。"""
    return hashlib.sha256(("qrzd-pw:" + (stored_hash or "")).encode("utf-8")).hexdigest()[:16]


def normalize_menu_permissions(perms) -> list:
    """将菜单权限输入归一化并严格按 MENU_CATALOG 白名单过滤、去重、保序。"""
    if isinstance(perms, str):
        raw = perms.strip()
        if not raw:
            return []
        try:
            perms = json.loads(raw)
        except Exception:
            return []
    if not isinstance(perms, (list, tuple, set)):
        return []
    selected = {str(p).strip() for p in perms if str(p).strip() in _MENU_KEY_SET}
    return [k for k in ALL_MENU_KEYS if k in selected]


def sanitize_public_user(user):
    """对外 API 返回前剥离内部敏感字段（如 pw_fp / password_hash / password_salt）。"""
    if not isinstance(user, dict):
        return user
    return {
        k: v for k, v in user.items()
        if k not in ("pw_fp", "password_hash", "password_salt", "menu_permissions")
    }


def _row_to_user(row: dict) -> dict:
    """数据库用户行 → 内部/公开用户对象（含 pw_fp，对外返回前须调用 sanitize_public_user）。"""
    is_sa = bool(int(row.get("is_superadmin") or 0))
    status = int(row.get("status") if row.get("status") is not None else 0)
    username = str(row.get("username") or "").strip()
    display_name = str(row.get("display_name") or "").strip() or username
    pages = list(ALL_MENU_KEYS) if is_sa else normalize_menu_permissions(row.get("menu_permissions"))
    role = "admin" if is_sa else "user"
    return {
        "id": row.get("id"),
        "username": username,
        "name": display_name,
        "display": display_name,
        "is_superadmin": is_sa,
        "role": role,
        "role_label": ROLE_LABELS[role],
        "pages": pages,
        "status": status,
        "pw_fp": _password_fingerprint(str(row.get("password_hash") or "")),
    }


def _fetch_user_row(username: str):
    """按用户名查询 qrzd_stats_dashboard_user。失败抛异常，由调用方转为 AUTH_UNAVAILABLE。"""
    import core_service

    conn = core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id, username, display_name, password_salt, password_hash, "
                f"is_superadmin, status, menu_permissions, remark, last_login_at "
                f"FROM {USER_TABLE} WHERE username = %s LIMIT 1",
                (username,),
            )
            row = cur.fetchone()
            return dict(row) if row else None
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _update_last_login(user_id):
    """最佳努力更新最近登录时间，失败不影响登录流程。"""
    if not user_id or _IS_DEV_OR_TEST:
        return
    try:
        import core_service
        conn = core_service.get_db_connection(core_service.DB_CONFIG)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE {USER_TABLE} SET last_login_at = NOW() WHERE id = %s",
                    (int(user_id),),
                )
            conn.commit()
        finally:
            conn.close()
    except Exception as ex:
        print(f"[WARN] auth_service: 更新 last_login_at 失败: {ex}", file=sys.stderr, flush=True)


def _get_cached_user_row(username: str, use_cache: bool = True):
    """带 30s TTL 缓存查询用户行。返回 (row|None, error)。"""
    key = (username or "").strip().lower()
    if not key:
        return None, None
    now = time.time()
    if use_cache:
        with _USER_CACHE_LOCK:
            hit = _USER_CACHE.get(key)
            if hit and hit[0] > now:
                _USER_CACHE.move_to_end(key)
                return hit[1], None
            if hit:
                _USER_CACHE.pop(key, None)
    try:
        row = _fetch_user_row(key)
    except Exception as ex:
        return None, ex
    _remember_user_row(key, row)
    return row, None


def invalidate_user_cache(username: str = None):
    """立即失效用户缓存（编辑/启禁用/改权/重置密码/测试后调用）。"""
    with _USER_CACHE_LOCK:
        if username is None:
            _USER_CACHE.clear()
        else:
            _USER_CACHE.pop(str(username).strip().lower(), None)


def _remember_user_row(username: str, row):
    key = (username or "").strip().lower()
    if not key:
        return
    with _USER_CACHE_LOCK:
        _USER_CACHE[key] = (time.time() + USER_CACHE_TTL, row)
        _USER_CACHE.move_to_end(key)
        while len(_USER_CACHE) > USER_CACHE_MAX:
            _USER_CACHE.popitem(last=False)


def ensure_user_table():
    """确保独立用户表 qrzd_stats_dashboard_user 已存在（兼容 MySQL 5.6.16）。"""
    import core_service

    if not core_service.DB_CONFIG.get("host"):
        return False
    conn = core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)
    try:
        with conn.cursor() as cur:
            cur.execute(_CREATE_USER_TABLE_SQL)
        conn.commit()
        return True
    finally:
        conn.close()


def bootstrap_initial_admin():
    """仅当表为空且已配置 QRZD_INIT_ADMIN_USER 与 QRZD_INIT_ADMIN_PASSWORD(>=8位) 时创建首个超管。"""
    import core_service

    if not core_service.DB_CONFIG.get("host"):
        return False
    init_user = os.environ.get("QRZD_INIT_ADMIN_USER", "").strip().lower()
    init_pass = os.environ.get("QRZD_INIT_ADMIN_PASSWORD", "")
    init_name = os.environ.get("QRZD_INIT_ADMIN_NAME", "超级管理员").strip() or "超级管理员"

    conn = core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS c FROM {USER_TABLE}")
            row = cur.fetchone()
            cnt = int((row["c"] if isinstance(row, dict) else row[0]) or 0)
            if cnt > 0:
                return False
            if not init_user or not init_pass:
                print(
                    "[WARN] auth_service: qrzd_stats_dashboard_user 表为空且未配置 QRZD_INIT_ADMIN_USER / "
                    "QRZD_INIT_ADMIN_PASSWORD；请运行 python auth_service.py init-admin 初始化首个超级管理员。",
                    file=sys.stderr,
                    flush=True,
                )
                return False
            if not USERNAME_RE.match(init_user):
                print(
                    "[WARN] auth_service: QRZD_INIT_ADMIN_USER 格式非法（需 3-32 位字母/数字/._-），跳过自动初始化。",
                    file=sys.stderr,
                    flush=True,
                )
                return False
            if len(init_pass) < MIN_PASSWORD_LEN or len(init_pass) > MAX_PASSWORD_LEN:
                print(
                    f"[WARN] auth_service: QRZD_INIT_ADMIN_PASSWORD 长度须在 {MIN_PASSWORD_LEN}-{MAX_PASSWORD_LEN} 之间，跳过自动初始化。",
                    file=sys.stderr,
                    flush=True,
                )
                return False
            salt, pw_hash = hash_password(init_pass)
            cur.execute(
                f"INSERT INTO {USER_TABLE} "
                f"(username, display_name, password_salt, password_hash, is_superadmin, status, menu_permissions, remark, created_by, updated_by) "
                f"VALUES (%s, %s, %s, %s, 1, 1, %s, '系统初始化超管', 'system', 'system')",
                (init_user, init_name, salt, pw_hash, json.dumps(ALL_MENU_KEYS)),
            )
        conn.commit()
        invalidate_user_cache(init_user)
        print(f"[INFO] auth_service: 已自动初始化首个超级管理员账号 '{init_user}'。", flush=True)
        return True
    finally:
        conn.close()


# ==============================================================================
# Token jti 吊销持久化
# ==============================================================================
def _persist_revoked_jti(jti: str, expires_at: int):
    if _IS_DEV_OR_TEST:
        return
    try:
        import core_service
        if not core_service.DB_CONFIG.get("host"):
            return
        conn = core_service.get_db_connection(core_service.DB_CONFIG)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT IGNORE INTO {REVOKED_TABLE} (jti, expires_at) VALUES (%s, %s)",
                    (jti, int(expires_at)),
                )
                cur.execute(f"DELETE FROM {REVOKED_TABLE} WHERE expires_at < %s LIMIT 200", (int(time.time()),))
            conn.commit()
        finally:
            conn.close()
    except Exception as ex:
        print(f"[WARN] auth_service: 持久化吊销 JTI 失败（已写入内存）: {ex}", file=sys.stderr, flush=True)


def _remember_revoked_jti(jti: str, exp_ts: float, now: float):
    """写入内存 JTI 黑名单并执行过期清理与 LRU 上界淘汰（调用方须持有 _REVOKED_LOCK）。"""
    _REVOKED_JTIS[jti] = exp_ts
    _REVOKED_JTIS.move_to_end(jti)
    _REVOKED_NEG_CACHE.pop(jti, None)
    if len(_REVOKED_JTIS) > REVOKED_MAX_KEYS:
        for k in [k for k, v in _REVOKED_JTIS.items() if v < now]:
            _REVOKED_JTIS.pop(k, None)
        while len(_REVOKED_JTIS) > REVOKED_MAX_KEYS:
            _REVOKED_JTIS.popitem(last=False)


def _check_revoked_jti_db(jti: str, raise_on_db_error: bool = False) -> bool:
    if _IS_DEV_OR_TEST:
        return False
    now = time.time()
    with _REVOKED_LOCK:
        neg_exp = _REVOKED_NEG_CACHE.get(jti)
        if neg_exp is not None and neg_exp > now:
            return False
        if neg_exp is not None:
            _REVOKED_NEG_CACHE.pop(jti, None)
    try:
        import core_service
        if not core_service.DB_CONFIG.get("host"):
            return False
        conn = core_service.get_db_connection(core_service.DB_CONFIG)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT expires_at FROM {REVOKED_TABLE} WHERE jti = %s LIMIT 1",
                    (jti,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
    except Exception as ex:
        print(f"[ERROR] auth_service: 查询吊销 JTI 失败（fail-closed）: {ex}", file=sys.stderr, flush=True)
        if raise_on_db_error:
            raise AuthUnavailableError(str(ex))
        return True
    if row:
        exp_ts = int(row["expires_at"]) if isinstance(row, dict) else int(row[0])
        if exp_ts >= now:
            with _REVOKED_LOCK:
                _remember_revoked_jti(jti, exp_ts, now)
            return True
    with _REVOKED_LOCK:
        _REVOKED_NEG_CACHE[jti] = now + REVOKED_NEG_TTL
        _REVOKED_NEG_CACHE.move_to_end(jti)
        while len(_REVOKED_NEG_CACHE) > REVOKED_NEG_MAX:
            _REVOKED_NEG_CACHE.popitem(last=False)
    return False


def revoke_token_jti(token: str):
    """吊销给定 token 的 jti（登出 / 续签换新 / 改密时调用）。"""
    payload = _decode_payload(token, verify_exp=False)
    if not payload:
        return
    jti = str(payload.get("jti") or "").strip()
    if not jti:
        return
    exp = int(payload.get("exp") or (time.time() + TOKEN_TTL_SECONDS))
    expires_at = exp + TOKEN_REFRESH_GRACE_SECONDS
    now = time.time()
    with _REVOKED_LOCK:
        _remember_revoked_jti(jti, expires_at, now)
    _persist_revoked_jti(jti, expires_at)


def is_jti_revoked(jti: str, raise_on_db_error: bool = False) -> bool:
    if not jti:
        return False
    now = time.time()
    with _REVOKED_LOCK:
        exp = _REVOKED_JTIS.get(jti)
        if exp is not None:
            if exp < now:
                _REVOKED_JTIS.pop(jti, None)
                return False
            return True
    return _check_revoked_jti_db(jti, raise_on_db_error=raise_on_db_error)


def clear_revoked_tokens():
    with _REVOKED_LOCK:
        _REVOKED_JTIS.clear()
        _REVOKED_NEG_CACHE.clear()


# ==============================================================================
# 登录防爆破限流
# ==============================================================================
def _prune_fail_map(store: OrderedDict, cutoff: float):
    expired = [k for k, hits in store.items() if not hits or hits[-1] <= cutoff]
    for k in expired:
        store.pop(k, None)
    while len(store) > LOGIN_FAIL_MAX_KEYS:
        store.popitem(last=False)


def check_login_rate_limit(ip: str, username: str) -> bool:
    """检查是否触发登录防爆破锁定（双维度）。True=允许继续尝试，False=已锁定(429)。"""
    ip_norm = (ip or "").strip()
    key = (ip_norm, (username or "").strip().lower())
    now = time.time()
    cutoff = now - LOGIN_FAIL_WINDOW_SECONDS
    with _LOGIN_FAILS_LOCK:
        hits = [ts for ts in _LOGIN_FAILS.get(key, ()) if ts > cutoff]
        if hits:
            _LOGIN_FAILS[key] = hits
            _LOGIN_FAILS.move_to_end(key)
        else:
            _LOGIN_FAILS.pop(key, None)
        ip_hits = [ts for ts in _LOGIN_IP_FAILS.get(ip_norm, ()) if ts > cutoff]
        if ip_hits:
            _LOGIN_IP_FAILS[ip_norm] = ip_hits
            _LOGIN_IP_FAILS.move_to_end(ip_norm)
        else:
            _LOGIN_IP_FAILS.pop(ip_norm, None)
        return len(hits) < LOGIN_FAIL_MAX and len(ip_hits) < LOGIN_IP_FAIL_MAX


def record_login_result(ip: str, username: str, ok: bool):
    """记录登录结果，成功则清空该 (ip, username) 失败计数。"""
    ip_norm = (ip or "").strip()
    key = (ip_norm, (username or "").strip().lower())
    now = time.time()
    cutoff = now - LOGIN_FAIL_WINDOW_SECONDS
    with _LOGIN_FAILS_LOCK:
        if ok:
            _LOGIN_FAILS.pop(key, None)
            return
        hits = [ts for ts in _LOGIN_FAILS.get(key, ()) if ts > cutoff]
        hits.append(now)
        _LOGIN_FAILS[key] = hits
        _LOGIN_FAILS.move_to_end(key)
        ip_hits = [ts for ts in _LOGIN_IP_FAILS.get(ip_norm, ()) if ts > cutoff]
        ip_hits.append(now)
        _LOGIN_IP_FAILS[ip_norm] = ip_hits
        _LOGIN_IP_FAILS.move_to_end(ip_norm)
        if len(_LOGIN_FAILS) > LOGIN_FAIL_MAX_KEYS:
            _prune_fail_map(_LOGIN_FAILS, cutoff)
        if len(_LOGIN_IP_FAILS) > LOGIN_FAIL_MAX_KEYS:
            _prune_fail_map(_LOGIN_IP_FAILS, cutoff)


# ==============================================================================
# 登录与 Token 校验
# ==============================================================================
def authenticate_detail(username: str, password: str):
    """仅校验 qrzd_stats_dashboard_user，返回 (user|None, reason)。"""
    raw_name = str(username or "").strip().lower()
    if not raw_name or not password or len(str(password)) > MAX_PASSWORD_LEN:
        return None, AUTH_INVALID
    row, err = _get_cached_user_row(raw_name, use_cache=False)
    if err is not None:
        return None, AUTH_UNAVAILABLE
    _remember_user_row(raw_name, row)
    if not row:
        verify_password(str(password), _DUMMY_SALT, _DUMMY_HASH)
        return None, AUTH_INVALID
    if not verify_password(password, str(row.get("password_salt") or ""), str(row.get("password_hash") or "")):
        return None, AUTH_INVALID
    if int(row.get("status") if row.get("status") is not None else 0) != 1:
        return None, AUTH_DISABLED
    user = _row_to_user(row)
    _update_last_login(user.get("id"))
    return user, AUTH_OK


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str) -> str:
    return hmac.new(TOKEN_SECRET.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def create_token(user: dict) -> str:
    payload = {
        "u": user["username"],
        "r": "admin" if user.get("is_superadmin") else user.get("role", "user"),
        "id": user.get("id"),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
        "jti": os.urandom(16).hex(),
    }
    if user.get("pw_fp"):
        payload["pw"] = user["pw_fp"]
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{body}.{_sign(body)}"


def _decode_payload(token: str, verify_exp: bool = True, raise_on_db_error: bool = False):
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    if not _safe_compare(sig, _sign(body)):
        return None
    try:
        payload = json.loads(_b64d(body).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if verify_exp and int(payload.get("exp", 0)) < time.time():
        return None
    if is_jti_revoked(str(payload.get("jti") or ""), raise_on_db_error=raise_on_db_error):
        return None
    return payload


def _user_from_payload(payload: dict, raise_on_db_error: bool = False):
    """按 payload 实时复核 qrzd_stats_dashboard_user 状态、密码指纹与最新菜单权限。"""
    username = str(payload.get("u", "") or "").strip().lower()
    pw_fp = str(payload.get("pw", "") or "")
    if not username or not pw_fp:
        return None
    row, err = _get_cached_user_row(username, use_cache=True)
    if err is not None:
        if raise_on_db_error:
            raise AuthUnavailableError(str(err))
        return None
    if not row:
        return None
    if int(row.get("status") if row.get("status") is not None else 0) != 1:
        return None
    user = _row_to_user(row)
    if not _safe_compare(pw_fp, user["pw_fp"]):
        return None
    return user


def verify_token_with_exp(token: str, raise_on_db_error: bool = False):
    """单次解码并复核 token，同时返回 (user|None, exp_ts)，避免鉴权与续签重复验签。"""
    payload = _decode_payload(token, verify_exp=True, raise_on_db_error=raise_on_db_error)
    if not payload:
        return None, 0
    user = _user_from_payload(payload, raise_on_db_error=raise_on_db_error)
    if not user:
        return None, 0
    try:
        exp_ts = int(payload.get("exp", 0) or 0)
    except Exception:
        exp_ts = 0
    return user, exp_ts


def verify_token(token: str):
    user, _ = verify_token_with_exp(token, raise_on_db_error=False)
    return user


def token_exp(token: str):
    payload = _decode_payload(token, verify_exp=False)
    if not payload:
        return 0
    try:
        return int(payload.get("exp", 0) or 0)
    except Exception:
        return 0


def maybe_refresh_token(token: str, min_remaining: int = 0):
    payload = _decode_payload(token, verify_exp=False)
    if not payload:
        return None
    exp = int(payload.get("exp", 0) or 0)
    now = time.time()
    if exp - now > min_remaining:
        return None
    if exp + TOKEN_REFRESH_GRACE_SECONDS < now:
        return None
    user = _user_from_payload(payload)
    if not user:
        return None
    return create_token(user)


def refresh_token_with_user(token: str):
    """单次查库续签并返回 (new_token, user, reason)，供 /api/auth/refresh 复用避免二次查库。"""
    payload = _decode_payload(token, verify_exp=False, raise_on_db_error=True)
    if not payload:
        return None, None, AUTH_INVALID
    exp = int(payload.get("exp", 0))
    if exp + TOKEN_REFRESH_GRACE_SECONDS < time.time():
        return None, None, AUTH_INVALID
    user = _user_from_payload(payload, raise_on_db_error=True)
    if not user:
        return None, None, AUTH_INVALID
    revoke_token_jti(token)
    return create_token(user), user, AUTH_OK


def refresh_token(token: str):
    new_tok, _user, reason = refresh_token_with_user(token)
    return new_tok, reason


# ==============================================================================
# 菜单驱动接口鉴权（默认拒绝，严格对齐 backend/server.py 真实路由）
# ==============================================================================
_COMMON_AUTH_PATHS = {
    "/api/auth/me",
    "/api/auth/logout",
    "/api/auth/change-password",
    "/api/periods",
    "/api/merchants",
}

_STATS_SHARED_PATHS = {
    "/api/stats/overview",
    "/api/stats/trend",
    "/api/stats/channels",
    "/api/stats/top-merchants",
    "/api/stats/hourly",
}

_REPORT_SHARED_PATHS = {
    "/api/task/status",
    "/api/task/clear-logs",
    "/api/files",
    "/api/download",
    "/api/config",
    "/api/open-dir",
}

_EXACT_PATH_PAGES = {
    "/api/stats/merchants": {"dashboard"},
    "/api/stats/silent-merchants": {"silent_merchants"},
    "/api/analytics/business": {"business"},
    "/api/analytics/annual": {"annual"},
    "/api/analytics/product": {"product"},
    "/api/analytics/product/rank": {"product"},
    "/api/analytics/own-magazines": {"own_magazines"},
    "/api/analytics/user": {"user"},
    "/api/analytics/user/frequency": {"user"},
    "/api/analytics/rfm": {"user"},
    "/api/analytics/region": {"region"},
    "/api/analytics/region/cities": {"region"},
    "/api/analytics/region/rank": {"region"},
    "/api/analytics/channel": {"channel"},
    "/api/analytics/screen": {"screen"},
    "/api/analytics/subscription": {"subscription"},
    "/api/analytics/subscription/schools": {"subscription"},
    "/api/analytics/unrenewed": {"subscription"},
    "/api/analytics/unrenewed/page": {"subscription"},
    "/api/analytics/pay": {"pay"},
    "/api/analytics/unpaid": {"pay"},
    "/api/analytics/unpaid/page": {"pay"},
    "/api/analytics/school": {"school"},
    "/api/analytics/school/detail": {"school"},
    "/api/analytics/schools": {"school"},
    "/api/analytics/alerts": {"targets"},
    "/api/analytics/forecast": {"targets"},
    "/api/task/tax": {"tax"},
    "/api/task/detail": {"detail"},
    "/api/task/finance": {"finance"},
}

_EXPORT_TOPIC_PAGES = {
    "business": {"business"},
    "annual": {"annual"},
    "product": {"product"},
    "own_magazines": {"own_magazines"},
    "own-magazines": {"own_magazines"},
    "user": {"user"},
    "region": {"region"},
    "channel": {"channel"},
    "subscription": {"subscription"},
    "unrenewed": {"subscription"},
    "pay": {"pay"},
    "unpaid": {"pay"},
    "school": {"school"},
    "silent_merchants": {"silent_merchants"},
    "silent-merchants": {"silent_merchants"},
    "reconciliation": {"reconciliation"},
    "reconciliation_withdrawals": {"reconciliation"},
    "reconciliation-withdrawals": {"reconciliation"},
    "reconciliation_periods": {"reconciliation"},
    "reconciliation-periods": {"reconciliation"},
}


def api_allowed(user: dict, method: str, path: str) -> bool:
    """菜单驱动 API 权限校验（默认拒绝）。"""
    if not user:
        return False
    m = (method or "GET").upper()
    if path in _COMMON_AUTH_PATHS:
        return True
    if bool(user.get("is_superadmin")):
        return True

    pages = set(user.get("pages") or [])
    if not pages:
        return False

    # 仅超级管理员可访问：调度、审计、手动触发 DQ 校验
    if path.startswith("/api/scheduler/") or path.startswith("/api/audit/"):
        return False
    if path == "/api/dq/run":
        return False

    # 用户管理
    if path == "/api/users" or path.startswith("/api/users/"):
        return "users" in pages

    # 平台运维：DQ 只读查看、周报/月报
    if path.startswith("/api/dq/"):
        return m == "GET" and "platform" in pages
    if path.startswith("/api/reports/"):
        return "platform" in pages

    # 目标管理
    if path == "/api/targets" or path.startswith("/api/targets/"):
        return "targets" in pages

    # 资金对账中心（纯只读）
    if path.startswith("/api/reconciliation/"):
        return m == "GET" and "reconciliation" in pages

    # 跟进记录：沉默商户 / 期满续订 / 支付转化 任一菜单可读写
    if path == "/api/ops/followups" or path.startswith("/api/ops/followups/"):
        return bool(pages & {"silent_merchants", "subscription", "pay"})

    # 运营概览与大屏共享的 /api/stats/*
    if path in _STATS_SHARED_PATHS:
        return bool(pages & {"dashboard", "screen"})

    # 报表与导出共享接口
    if path in _REPORT_SHARED_PATHS:
        return bool(pages & set(REPORT_MENU_KEYS))

    # 精确匹配业务接口
    required = _EXACT_PATH_PAGES.get(path)
    if required is not None:
        return bool(pages & required)

    # 导出主题接口
    if path.startswith("/api/export/"):
        topic = path[len("/api/export/"):].strip("/").lower()
        exp_pages = _EXPORT_TOPIC_PAGES.get(topic)
        return bool(exp_pages and (pages & exp_pages))

    return False


def _cli_init_admin(args):
    ensure_user_table()
    username = str(args.username or "").strip().lower()
    if not USERNAME_RE.match(username):
        print("错误：登录账号须为 3-32 位字母/数字/._-", file=sys.stderr)
        sys.exit(1)
    pw = args.password
    if not pw:
        pw = getpass.getpass(f"请输入 {username} 的密码（{MIN_PASSWORD_LEN}-{MAX_PASSWORD_LEN} 位）: ")
        pw2 = getpass.getpass("请再次确认密码: ")
        if pw != pw2:
            print("错误：两次输入的密码不一致", file=sys.stderr)
            sys.exit(1)
    if len(pw) < MIN_PASSWORD_LEN or len(pw) > MAX_PASSWORD_LEN:
        print(f"错误：密码长度须在 {MIN_PASSWORD_LEN}-{MAX_PASSWORD_LEN} 位之间", file=sys.stderr)
        sys.exit(1)
    display_name = str(args.name or username).strip() or username
    salt, pw_hash = hash_password(pw)

    import core_service
    conn = core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT id FROM {USER_TABLE} WHERE username = %s LIMIT 1", (username,))
            existing = cur.fetchone()
            if existing:
                if not args.reset_password:
                    print(f"错误：账号 '{username}' 已存在；如需重置密码请加 --reset-password", file=sys.stderr)
                    sys.exit(1)
                cur.execute(
                    f"UPDATE {USER_TABLE} SET password_salt = %s, password_hash = %s, is_superadmin = 1, "
                    f"status = 1, display_name = %s, updated_by = 'cli' WHERE username = %s",
                    (salt, pw_hash, display_name, username),
                )
                conn.commit()
                invalidate_user_cache(username)
                print(f"[OK] 已重置超级管理员 '{username}' 的密码并恢复启用。")
            else:
                cur.execute(
                    f"INSERT INTO {USER_TABLE} "
                    f"(username, display_name, password_salt, password_hash, is_superadmin, status, menu_permissions, remark, created_by, updated_by) "
                    f"VALUES (%s, %s, %s, %s, 1, 1, %s, 'CLI 初始化超管', 'cli', 'cli')",
                    (username, display_name, salt, pw_hash, json.dumps(ALL_MENU_KEYS)),
                )
                conn.commit()
                invalidate_user_cache(username)
                print(f"[OK] 已创建超级管理员 '{username}'。")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="独立账号认证管理工具")
    sub = parser.add_subparsers(dest="cmd")

    p_init = sub.add_parser("init-admin", help="创建或重置首个超级管理员账号")
    p_init.add_argument("--username", required=True, help="登录账号（3-32 位字母/数字/._-）")
    p_init.add_argument("--name", default="超级管理员", help="显示姓名")
    p_init.add_argument("--password", default="", help="密码（建议留空由交互式输入）")
    p_init.add_argument("--reset-password", action="store_true", help="账号已存在时重置密码并恢复启用")

    p_hash = sub.add_parser("hash", help="生成 PBKDF2-HMAC-SHA256 盐与哈希")
    p_hash.add_argument("password", help="待哈希明文密码")

    cli_args = parser.parse_args()
    if cli_args.cmd == "init-admin":
        _cli_init_admin(cli_args)
    elif cli_args.cmd == "hash":
        s, h = hash_password(cli_args.password)
        print(json.dumps({"salt": s, "hash": h}, ensure_ascii=False))
    else:
        parser.print_help()
