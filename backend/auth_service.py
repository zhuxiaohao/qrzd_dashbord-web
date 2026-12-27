# -*- coding: utf-8 -*-
"""
登录认证与权限（qrzd_admin 主登录源 + 本地兜底账号）

登录源（双通道）：
1. qrzd_admin（主）：征订系统管理员表，密码为 Shiro MD5（wx@wx@666@xw 盐，迭代 2 次）。
   - 仅允许 status=0 且 admin_account_status=1（正常）的账号；
   - 仅允许 admin_type=2（微校网内部账号）登录；admin_type=1（商家/代理商组织）返回无权限；
   - 看板角色映射（看板只有 admin / ops / finance 三个角色）：
       * 默认：所有可登录的内部账号 → admin（可访问全部看板与报表功能）
       * 可用环境变量 QRZD_OPS_USERS / QRZD_FINANCE_USERS（逗号分隔用户名）覆盖为 ops / finance
   - Token 内保存来源与用户 id；每次校验 token 时通过短时缓存（60s）复核数据库账号状态，
     账号被禁用 / 删除 / 密码重置后旧 token 会较快失效。
2. 本地固定账号（兜底，可用 QRZD_LOCAL_AUTH=0 关闭）：
   - 用于环境变量 / 部署脚本的连通性验证（admin / ops / finance），以及与 qrzd_admin 同名时优先本地账号；
   - 密码为 PBKDF2-SHA256 加盐哈希；运行 `python auth_service.py hash <新密码>` 可生成新 salt/hash。

Token：base64url(payload).hmac_sha256，HMAC 密钥取环境变量 QRZD_TOKEN_SECRET。
"""
import base64
from collections import OrderedDict
import hashlib
import hmac
import json
import os
import sys
import threading
import time

from env_loader import load_dotenv_once

load_dotenv_once()

# 运行环境（BE-01：prod 下强校验密钥，fail-closed）
QRZD_ENV = os.environ.get("QRZD_ENV", "prod").strip().lower()
_IS_DEV_OR_TEST = QRZD_ENV in ("dev", "test")

# token 有效期（12 小时）；到期前前端自动调用 /api/auth/refresh 续签
TOKEN_TTL_SECONDS = 12 * 3600
# token 过期后仍允许续签的宽限期（BE-05：收紧为 30 分钟）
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
    TOKEN_SECRET = _RAW_TOKEN_SECRET

# BE-02：默认关闭本地兜底账号，且源码不内置任何弱口令哈希
_LOCAL_AUTH_RAW = os.environ.get("QRZD_LOCAL_AUTH", "0").strip().lower()
LOCAL_AUTH_ENABLED = _LOCAL_AUTH_RAW not in ("0", "false", "off", "no")


def _load_local_users() -> dict:
    """仅从环境变量 QRZD_LOCAL_USERS_JSON 读取本地应急账号，源码零硬编码口令。"""
    raw = os.environ.get("QRZD_LOCAL_USERS_JSON", "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {}
        out = {}
        for k, v in data.items():
            if isinstance(v, dict) and v.get("salt") and v.get("hash") and v.get("role"):
                uname = str(k).strip().lower()
                out[uname] = {
                    "username": uname,
                    "display": str(v.get("display") or uname),
                    "role": str(v.get("role")).strip().lower(),
                    "salt": str(v["salt"]),
                    "hash": str(v["hash"]),
                }
        return out
    except Exception:
        print("[WARN] auth_service: QRZD_LOCAL_USERS_JSON 解析失败，已忽略。", flush=True)
        return {}


_USERS = _load_local_users()

# 允许用中文角色名登录（仅本地固定账号）
_ALIASES = {
    "管理员": "admin",
    "运营": "ops",
    "财务": "finance",
}

ROLE_LABELS = {"admin": "管理员", "ops": "运营", "finance": "财务"}

# 各角色可见的页面（与前端 App.vue 导航菜单严格一致）
_OPS_PAGES = [
    "dashboard", "business", "annual", "product", "own_magazines", "user", "region", "channel",
    "subscription", "pay", "school", "targets", "screen", "platform", "silent_merchants",
]
_FINANCE_PAGES = ["tax", "detail", "finance"]
ROLE_PAGES = {
    "admin": _OPS_PAGES + _FINANCE_PAGES,
    "ops": list(_OPS_PAGES),
    "finance": list(_FINANCE_PAGES),
}

# ==============================================================================
# qrzd_admin 认证参数（与 Java 端 MyShiroRealm / AccountServiceImpl 保持一致）
# ==============================================================================
_SHIRO_SALT_ENV = os.environ.get("QRZD_SHIRO_SALT", "").strip()
if _IS_DEV_OR_TEST:
    SHIRO_SALT = _SHIRO_SALT_ENV or "wx@wx@666@xw"
else:
    if (not _SHIRO_SALT_ENV) or _SHIRO_SALT_ENV == "change-me-to-your-shiro-salt":
        raise RuntimeError(
            "安全配置缺失：生产环境必须配置环境变量 QRZD_SHIRO_SALT"
        )
    SHIRO_SALT = _SHIRO_SALT_ENV
SHIRO_ITERATIONS = 2
# admin_type：1=商家组织，2=微校网（仅内部账号可进运营看板）
ADMIN_TYPE_WEIXIAO = 2
# admin_account_status：1=正常，2=禁用
ADMIN_STATUS_VALID = 1
ADMIN_STATUS_DISABLED = 2

# 认证失败原因（供登录接口映射 HTTP 状态码/提示）
AUTH_OK = "ok"
AUTH_INVALID = "invalid"            # 账号或密码错误
AUTH_DISABLED = "disabled"          # 账号被禁用
AUTH_FORBIDDEN = "forbidden"        # 非内部账号，无看板访问权限
AUTH_UNAVAILABLE = "unavailable"    # 认证服务暂不可用（数据库异常）

# 数据库账号状态缓存：username -> (expire_ts, snapshot|None)（有界 LRU）
_DB_USER_CACHE = OrderedDict()
_DB_USER_CACHE_LOCK = threading.Lock()
DB_USER_CACHE_TTL = 60
DB_USER_CACHE_MAX = 1024

# 登录防爆破（BE-11）：同时维护 (ip, username) 与纯 ip 双维度滑动窗口 + 有界 LRU
_LOGIN_FAILS = OrderedDict()
_LOGIN_IP_FAILS = OrderedDict()
_LOGIN_FAILS_LOCK = threading.Lock()
LOGIN_FAIL_WINDOW_SECONDS = 300
LOGIN_FAIL_MAX = 10
LOGIN_IP_FAIL_MAX = 50
LOGIN_FAIL_MAX_KEYS = 4096

# Token jti 吊销黑名单（V2-BE-03：内存热缓存 + 仅淘汰已过期条目 + 可选 MySQL 持久化）
# 收敛策略：_REVOKED_JTIS 按每条记录 expires_at 到期惰性淘汰自动收敛，非固定硬上限截断
# （REVOKED_MAX_KEYS 仅作为清理触发阈值，超限时先剔除已过期条目）。
# 多 worker 权衡：_REVOKED_NEG_CACHE 为单进程负缓存（未吊销查询结果），TTL=REVOKED_NEG_TTL(60s)；
# 某 worker 上完成的吊销最多需 60s 才会在其它 worker 的负缓存失效，这是为降低 DB 查询压力
# 接受的短暂一致性窗口（可调小 TTL 或关闭负缓存换取更强一致性）。
_REVOKED_JTIS = OrderedDict()
_REVOKED_NEG_CACHE = OrderedDict()
_REVOKED_LOCK = threading.Lock()
REVOKED_MAX_KEYS = 8192
REVOKED_NEG_TTL = 60
REVOKED_NEG_MAX = 4096
REVOKED_TABLE = "qrzd_revoked_jti"


def _persist_revoked_jti(jti: str, expires_at: int):
    """最佳努力持久化吊销 JTI 至数据库，失败时降级内存并告警。"""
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


def _check_revoked_jti_db(jti: str) -> bool:
    """检查数据库是否存在吊销记录（带短 TTL 负缓存）。"""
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
        print(f"[WARN] auth_service: 查询吊销 JTI 失败（降级内存态）: {ex}", file=sys.stderr, flush=True)
        return False
    if row:
        exp_ts = int(row["expires_at"]) if isinstance(row, dict) else int(row[0])
        if exp_ts >= now:
            with _REVOKED_LOCK:
                _REVOKED_JTIS[jti] = exp_ts
                _REVOKED_JTIS.move_to_end(jti)
            return True
    with _REVOKED_LOCK:
        _REVOKED_NEG_CACHE[jti] = now + REVOKED_NEG_TTL
        _REVOKED_NEG_CACHE.move_to_end(jti)
        while len(_REVOKED_NEG_CACHE) > REVOKED_NEG_MAX:
            _REVOKED_NEG_CACHE.popitem(last=False)
    return False


def revoke_token_jti(token: str):
    """吊销给定 token 的 jti（登出 / 续签换新时调用）。"""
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
        _REVOKED_JTIS[jti] = expires_at
        _REVOKED_JTIS.move_to_end(jti)
        _REVOKED_NEG_CACHE.pop(jti, None)
        if len(_REVOKED_JTIS) > REVOKED_MAX_KEYS:
            for k in [k for k, v in _REVOKED_JTIS.items() if v < now]:
                _REVOKED_JTIS.pop(k, None)
    _persist_revoked_jti(jti, expires_at)


def is_jti_revoked(jti: str) -> bool:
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
    return _check_revoked_jti_db(jti)


def clear_revoked_tokens():
    with _REVOKED_LOCK:
        _REVOKED_JTIS.clear()
        _REVOKED_NEG_CACHE.clear()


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


def sanitize_public_user(user):
    """对外 API 返回前剥离内部字段（如 pw_fp）。"""
    if not isinstance(user, dict):
        return user
    return {k: v for k, v in user.items() if k != "pw_fp"}


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000
    ).hex()


def shiro_md5(password: str, salt: str = SHIRO_SALT, iterations: int = SHIRO_ITERATIONS) -> str:
    """复现 Java Shiro SimpleHash("MD5", password, salt, 2).toHex()。"""
    raw = (salt + password).encode("utf-8")
    digest = hashlib.md5(raw).digest()
    for _ in range(iterations - 1):
        digest = hashlib.md5(digest).digest()
    return digest.hex()


def _env_user_set(name: str) -> set:
    raw = os.environ.get(name, "")
    return {u.strip().lower() for u in raw.split(",") if u.strip()}


def _role_for_admin_record(username: str):
    """BE-03：仅按显式白名单映射角色；未命中任何白名单返回 None 并拒绝登录。"""
    name = (username or "").strip().lower()
    if name in _env_user_set("QRZD_ADMIN_USERS"):
        return "admin"
    if name in _env_user_set("QRZD_OPS_USERS"):
        return "ops"
    if name in _env_user_set("QRZD_FINANCE_USERS"):
        return "finance"
    return None


def public_user(username: str) -> dict:
    """本地固定账号的公开信息（保留原接口，供测试与兜底使用）。"""
    u = _USERS[username]
    return {
        "username": u["username"],
        "display": u["display"],
        "role": u["role"],
        "role_label": ROLE_LABELS.get(u["role"], u["role"]),
        "pages": ROLE_PAGES.get(u["role"], []),
    }


def _public_user_from_admin(record: dict) -> dict:
    """qrzd_admin 记录 → 公开用户信息（未授权角色由调用方拦截）。"""
    username = str(record.get("username") or "").strip()
    role = _role_for_admin_record(username)
    if role is None:
        return None
    display = (
        str(record.get("realname") or "").strip()
        or str(record.get("remark_name") or "").strip()
        or username
    )
    return {
        "id": record.get("id"),
        "username": username,
        "display": display,
        "role": role,
        "role_label": ROLE_LABELS.get(role, role),
        "pages": ROLE_PAGES.get(role, []),
        "source": "qrzd_admin",
        "admin_type": record.get("admin_type"),
        "role_level": record.get("role_level"),
    }


# ==============================================================================
# qrzd_admin 数据库读取（懒加载，避免导入 auth_service 即依赖 pymysql/网络）
# ==============================================================================
def _fetch_admin_record(username: str):
    """按用户名查询 qrzd_admin（status=0）。失败抛异常，由调用方转为 AUTH_UNAVAILABLE。"""
    import core_service  # 延迟导入，避免测试环境缺依赖时导入失败

    conn = core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, password, realname, remark_name, admin_type, "
                "admin_account_status, role_level, status "
                "FROM qrzd_admin WHERE username = %s AND status = 0 ORDER BY id ASC LIMIT 1",
                (username,),
            )
            row = cur.fetchone()
            return dict(row) if row else None
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _get_cached_admin_record(username: str, use_cache: bool = True):
    """带 60s TTL 缓存的 qrzd_admin 记录查询。返回 (record|None, error)。"""
    key = (username or "").strip()
    if not key:
        return None, None
    now = time.time()
    if use_cache:
        with _DB_USER_CACHE_LOCK:
            hit = _DB_USER_CACHE.get(key)
            if hit and hit[0] > now:
                _DB_USER_CACHE.move_to_end(key)
                return hit[1], None
            if hit:
                _DB_USER_CACHE.pop(key, None)
    try:
        record = _fetch_admin_record(key)
    except Exception as ex:
        return None, ex
    with _DB_USER_CACHE_LOCK:
        _DB_USER_CACHE[key] = (now + DB_USER_CACHE_TTL, record)
        _DB_USER_CACHE.move_to_end(key)
        while len(_DB_USER_CACHE) > DB_USER_CACHE_MAX:
            _DB_USER_CACHE.popitem(last=False)
    return record, None


def clear_user_cache(username: str = None):
    """清除 qrzd_admin 状态缓存（测试或后台变更后调用）。"""
    with _DB_USER_CACHE_LOCK:
        if username is None:
            _DB_USER_CACHE.clear()
        else:
            _DB_USER_CACHE.pop(username, None)


def _remember_admin_record(username: str, record):
    """把最新查询结果写入状态缓存（登录时调用，禁用/改密可立即影响旧 token）。"""
    key = (username or "").strip()
    if not key:
        return
    with _DB_USER_CACHE_LOCK:
        _DB_USER_CACHE[key] = (time.time() + DB_USER_CACHE_TTL, record)
        _DB_USER_CACHE.move_to_end(key)
        while len(_DB_USER_CACHE) > DB_USER_CACHE_MAX:
            _DB_USER_CACHE.popitem(last=False)


def _check_admin_record(record: dict):
    """校验 qrzd_admin 记录是否允许登录，返回 (ok_bool, reason, public_user|None)。"""
    if not record:
        return False, AUTH_INVALID, None
    status = record.get("admin_account_status")
    if status == ADMIN_STATUS_DISABLED or status != ADMIN_STATUS_VALID:
        return False, AUTH_DISABLED, None
    if record.get("admin_type") != ADMIN_TYPE_WEIXIAO:
        return False, AUTH_FORBIDDEN, None
    user = _public_user_from_admin(record)
    if user is None:
        return False, AUTH_FORBIDDEN, None
    return True, AUTH_OK, user


def _password_fingerprint(stored_hash: str) -> str:
    """密码哈希指纹：写入 token，密码被重置后旧 token 自动失效。"""
    return hashlib.sha256(("qrzd-pw:" + (stored_hash or "")).encode("utf-8")).hexdigest()[:16]


def _safe_compare(a, b) -> bool:
    """恒定时间字符串比较：两端统一转 UTF-8 bytes，避免非 ASCII 输入触发 TypeError。"""
    try:
        return hmac.compare_digest(str(a or "").encode("utf-8"), str(b or "").encode("utf-8"))
    except Exception:
        return False


def _db_authenticate(username: str, password: str):
    """用 qrzd_admin 校验用户名密码。返回 (user|None, reason)。"""
    record, err = _get_cached_admin_record(username, use_cache=False)
    if err is not None:
        return None, AUTH_UNAVAILABLE
    _remember_admin_record(username, record)
    if not record:
        return None, AUTH_INVALID
    stored = str(record.get("password") or "").strip().lower()
    if not stored:
        return None, AUTH_INVALID
    calc = shiro_md5(password)
    if not _safe_compare(calc, stored):
        return None, AUTH_INVALID
    ok, reason, user = _check_admin_record(record)
    if not ok:
        return None, reason
    user["pw_fp"] = _password_fingerprint(stored)
    return user, AUTH_OK


def authenticate_detail(username: str, password: str):
    """校验用户名密码，返回 (user|None, reason)。"""
    if not username or not password:
        return None, AUTH_INVALID
    raw_name = username.strip()
    if not raw_name:
        return None, AUTH_INVALID

    # 1) 本地固定账号优先（同名账号如 admin，保持原行为，也便于部署脚本连通性验证）
    if LOCAL_AUTH_ENABLED:
        local_name = _ALIASES.get(raw_name, raw_name).lower()
        if local_name in _USERS:
            u = _USERS[local_name]
            calc = _hash_password(password, u["salt"])
            if _safe_compare(calc, u["hash"]):
                return public_user(local_name), AUTH_OK
            # 同名本地账号密码不匹配时，再尝试 qrzd_admin（支持征订系统里新建的同名内部账号）；
            # 但对外统一返回“账号或密码错误”，不暴露数据库侧状态
            db_user, _db_reason = _db_authenticate(raw_name, password)
            if db_user:
                return db_user, AUTH_OK
            return None, AUTH_INVALID

    # 2) qrzd_admin 账号（MySQL 默认不区分大小写，直接按输入查询）
    return _db_authenticate(raw_name, password)


def authenticate(username: str, password: str):
    """兼容旧接口：成功返回公开用户信息，失败返回 None。"""
    user, _ = authenticate_detail(username, password)
    return user


# ---------------------------------------------------------------------------
# Token：base64url(payload).hmac_sha256
# ---------------------------------------------------------------------------
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str) -> str:
    return hmac.new(TOKEN_SECRET.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def create_token(user: dict) -> str:
    payload = {
        "u": user["username"],
        "r": user["role"],
        "src": user.get("source", "local"),
        "id": user.get("id"),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
        # 随机 nonce：同一秒内续签也得到不同 token（刷新端按字符串判断更新）
        # 128 bit 随机（32 位十六进制），避免短 jti 在高频签发下发生生日碰撞导致吊销误杀
        "jti": os.urandom(16).hex(),
    }
    if user.get("pw_fp"):
        payload["pw"] = user["pw_fp"]
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{body}.{_sign(body)}"


def _verify_db_token_user(username: str, pw_fp: str = ""):
    """校验数据库账号 token（BE-05：强制要求 pw_fp 非空且匹配）。"""
    if not pw_fp:
        return None
    record, err = _get_cached_admin_record(username, use_cache=True)
    if err is not None:
        # 数据库暂不可用：拒绝放行，要求重新登录
        return None
    if not record:
        return None
    ok, _reason, user = _check_admin_record(record)
    if not ok:
        return None
    stored = str(record.get("password") or "").strip().lower()
    stored_fp = _password_fingerprint(stored)
    if not _safe_compare(pw_fp, stored_fp):
        return None
    user["pw_fp"] = stored_fp
    return user


def _decode_payload(token: str, verify_exp: bool = True):
    """校验签名并解码 payload；签名错误 / 过期 / 格式非法返回 None。"""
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
    if is_jti_revoked(str(payload.get("jti") or "")):
        return None
    if verify_exp and int(payload.get("exp", 0)) < time.time():
        return None
    return payload


def _user_from_payload(payload: dict):
    """按 payload 复核登录源（qrzd_admin 状态/密码指纹、本地账号开关），返回公开用户或 None。"""
    username = str(payload.get("u", "") or "").strip()
    if not username:
        return None
    if payload.get("src") == "qrzd_admin":
        return _verify_db_token_user(username, str(payload.get("pw", "") or ""))
    # 本地固定账号或升级前签发的旧 token
    if LOCAL_AUTH_ENABLED and username in _USERS:
        return public_user(username)
    return None


def verify_token(token: str):
    """验证 token，成功返回公开用户信息，失败返回 None。"""
    payload = _decode_payload(token, verify_exp=True)
    if not payload:
        return None
    return _user_from_payload(payload)


def token_exp(token: str):
    """读取 token 的过期时间（epoch 秒）；无效返回 0。"""
    payload = _decode_payload(token, verify_exp=False)
    if not payload:
        return 0
    try:
        return int(payload.get("exp", 0) or 0)
    except Exception:
        return 0


def maybe_refresh_token(token: str, min_remaining: int = 0):
    """若 token 剩余有效期不足 min_remaining 秒（默认 0 即已过期但仍在宽限期），返回续签后的新 token；否则返回 None。"""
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


def refresh_token(token: str):
    """续签 token：签名有效且未超出宽限期、账号状态仍有效时，签发新 token。

    宽限期与旧 jti 策略说明：
      - TOKEN_REFRESH_GRACE_SECONDS（30 分钟）是「过期后仍可凭旧 token 续签」的窗口，
        不是旧 token 的继续可用期；续签成功即调用 revoke_token_jti(token) 立即吊销旧 jti
        （内存热缓存 + 可选 MySQL 持久化），防止旧 token 被重放或与新 token 双活。
      - 相比「延迟吊销」方案（保留短暂重叠窗口），立即吊销把重放面收敛到 0，代价是
        多标签页并发请求若恰好携带刚被换掉的旧 token 会收到 401 并触发前端一次续签，
        由前端统一 401 处理兜底，故选择即时吊销。
      - 内存吊销缓存（_REVOKED_JTIS）按每条记录 exp + 宽限期到期惰性淘汰自动收敛，
        非固定硬上限截断；未吊销负缓存（_REVOKED_NEG_CACHE）TTL 为 REVOKED_NEG_TTL（60s），
        多 worker 部署时各进程缓存独立，吊销最多 60s 后在其它 worker 生效（一致性换 DB 压力的权衡）。

    返回 (new_token|None, reason)：
      - AUTH_OK：成功，new_token 为新 token，user 为公开用户信息
      - AUTH_INVALID：token 无效 / 超出宽限期 / 账号已失效，需重新登录
    """
    payload = _decode_payload(token, verify_exp=False)
    if not payload:
        return None, AUTH_INVALID
    exp = int(payload.get("exp", 0))
    if exp + TOKEN_REFRESH_GRACE_SECONDS < time.time():
        return None, AUTH_INVALID
    user = _user_from_payload(payload)
    if not user:
        return None, AUTH_INVALID
    revoke_token_jti(token)
    return create_token(user), AUTH_OK


# ---------------------------------------------------------------------------
# 角色权限（API 层）
# ---------------------------------------------------------------------------
def api_allowed(user: dict, method: str, path: str) -> bool:
    """是否允许该用户访问此 API。管理员放行全部。"""
    if not user:
        return False
    role = user.get("role")
    if role == "admin":
        return True

    # 运营看板数据：运营可看
    if path.startswith("/api/stats/"):
        return role == "ops"

    # 运营分析（经营/商品/用户/区域/渠道/大屏）与明细导出：运营可看、可导出
    if path.startswith("/api/analytics/") or path.startswith("/api/export/"):
        return role == "ops"

    # 调度器状态：仅管理员（管理员在前面已放行）
    if path.startswith("/api/scheduler/"):
        return False

    # 平台工程：审计日志仅管理员；数据质量查看运营可看、手动校验仅管理员（管理员已放行）
    if path.startswith("/api/audit/"):
        return False
    if path == "/api/dq/run":
        return False
    if path.startswith("/api/dq/"):
        return role == "ops"

    # 报表订阅：生成、列表、下载仅运营可访问（管理员在前面已放行）
    if path.startswith("/api/reports/"):
        return role == "ops"

    # 目标管理 / 预警 / 预测 / RFM：运营可看可设（设置留审计），管理员已放行
    if path.startswith("/api/targets"):
        return role == "ops"

    # 异常名单运营跟进留痕：运营与管理员可读写（写操作留审计）
    if path.startswith("/api/ops/followups"):
        return role == "ops"

    # 报表文件列表与下载：仅财务（管理员在前面已放行）
    if path in ("/api/files", "/api/download"):
        return role == "finance"

    # 财务配置：仅财务与管理员
    if path == "/api/config":
        return role == "finance"

    # 任务执行与状态/清日志：仅财务与管理员
    if path.startswith("/api/task/"):
        return role == "finance"

    # 打开本地输出目录：仅财务
    if path == "/api/open-dir":
        return role == "finance"

    # 显式白名单：通用认证与基础字典接口
    if path in ("/api/auth/me", "/api/auth/logout", "/api/periods", "/api/merchants"):
        return True

    # P1-02：兜底默认拒绝，避免新增敏感接口被默认放行
    return False


if __name__ == "__main__":
    # 生成新密码的 salt/hash：
    #   python auth_service.py hash <新密码>
    if len(sys.argv) >= 3 and sys.argv[1] == "hash":
        pw = sys.argv[2]
        salt = os.urandom(16).hex()
        print(json.dumps({"salt": salt, "hash": _hash_password(pw, salt)}, ensure_ascii=False))
    else:
        print("用法: python auth_service.py hash <新密码>")
