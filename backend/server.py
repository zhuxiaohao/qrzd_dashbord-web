# -*- coding: utf-8 -*-
"""
报税与对账管理平台 — Web 版后端服务 (FastAPI)

职责：
  1. 复用 core_service.py 中已有的全部业务逻辑（直连 MySQL、生成 CSV/Excel）。
  2. 将三个业务模块包装成 HTTP 接口，采用「后台线程执行 + 前端轮询状态」模式。
  3. 提供快捷周期计算、商户列表加载、输出目录浏览与文件下载。

启动：
  python server.py            # 默认 127.0.0.1:8000
  python server.py --port 8100
"""
from contextlib import asynccontextmanager
from collections import deque
import os
import sys
import re
import math
import calendar
import ipaddress
import logging
import mimetypes
import threading
import argparse
import traceback
import uuid
import zipfile
from datetime import datetime, date
from typing import Optional
from urllib.parse import quote

# 修正 Windows 下 mimetypes 对 .js/.css 映射缺失的问题，
# 否则 StaticFiles 返回 text/plain，浏览器会拒绝执行 ES module
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/png", ".png")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/json", ".json")

# 新目录结构：core_service.py 与 server.py 同在 backend 目录，直接加入脚本目录
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_DASHBOARD_ROOT = os.path.dirname(_BACKEND_DIR)  # dashbord-web 根目录
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import core_service  # noqa: E402
import stats_service  # noqa: E402
import auth_service  # noqa: E402
import user_service  # noqa: E402
import export_service  # noqa: E402
import audit_service  # noqa: E402
import followup_service  # noqa: E402
import reconciliation_service  # noqa: E402
import dq as dq_mod  # noqa: E402
import report_service  # noqa: E402
import scheduler as scheduler_mod  # noqa: E402

from fastapi import FastAPI, HTTPException, Path, Query, Request, Response  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402
from pydantic import BaseModel, field_validator  # noqa: E402
from dateutil.relativedelta import relativedelta  # noqa: E402

# ==============================================================================
# 应用初始化（P1-01：CORSMiddleware 在所有 @app.middleware 之后注册，成为最外层）
# ==============================================================================
def _parse_trusted_proxies():
    raw = os.environ.get("QRZD_TRUSTED_PROXIES", "127.0.0.1/32,::1/128")
    nets = []
    for part in str(raw or "").split(","):
        p = part.strip()
        if not p:
            continue
        try:
            nets.append(ipaddress.ip_network(p, strict=False))
        except ValueError:
            continue
    return tuple(nets)


def _is_trusted_proxy(ip_str: str, nets) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(ip_obj in net for net in nets)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    try:
        yield
    finally:
        try:
            sched = getattr(scheduler_mod, "_scheduler", None)
            if sched is not None and getattr(sched, "running", False):
                sched.shutdown(wait=False)
        except Exception:
            pass
        try:
            core_service.close_all_pools()
        except Exception:
            pass


app = FastAPI(title="征订运营数据中心-数据看板 API", version="1.0.0", lifespan=_lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """P2-04：统一兜底未捕获异常，服务端打印完整堆栈，对外返回脱敏提示。"""
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"detail": "服务内部错误，请稍后重试或联系管理员"})


def _client_ip(request: Request) -> str:
    """仅当直连来源命中 QRZD_TRUSTED_PROXIES 白名单时信任转发头，XFF 从右向左取首个非受信合法 IP。"""
    direct = (request.client.host if request.client else "").strip()
    nets = _parse_trusted_proxies()
    if _is_trusted_proxy(direct, nets):
        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            for part in reversed(parts):
                try:
                    ip_obj = ipaddress.ip_address(part)
                except ValueError:
                    continue
                if not any(ip_obj in net for net in nets):
                    return str(ip_obj)[:64]
        real_ip = (request.headers.get("x-real-ip") or "").strip()
        if real_ip:
            try:
                return str(ipaddress.ip_address(real_ip))[:64]
            except ValueError:
                pass
    return direct[:64]


@app.middleware("http")
async def no_cache_html(request, call_next):
    """HTML 页面禁用缓存 + 下发安全响应头（FE-02）。"""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
    accept = request.headers.get("accept", "")
    if "text/html" in accept and not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; font-src 'self' data:; connect-src 'self'",
        )
    return response


# 无需登录即可访问的 API
_PUBLIC_API = {"/api/health", "/api/auth/login", "/api/auth/refresh"}

# 响应头返回续签后的 token（剩余有效期不足该阈值时，业务请求顺带续签）
TOKEN_REFRESH_THRESHOLD_SECONDS = 2 * 3600


@app.middleware("http")
async def auth_guard(request, call_next):
    """登录鉴权 + 角色权限拦截（BE-04：同步鉴权卸载至线程池，不阻塞事件循环）。"""
    path = request.url.path
    if request.method == "OPTIONS":
        return await call_next(request)
    if not path.startswith("/api/") or path in _PUBLIC_API:
        return await call_next(request)

    token = ""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    try:
        user, exp_ts = await run_in_threadpool(auth_service.verify_token_with_exp, token, True)
    except auth_service.AuthUnavailableError:
        return JSONResponse(status_code=503, content={"detail": "认证服务暂时不可用，请稍后重试"})
    if not user:
        return JSONResponse(status_code=401, content={"detail": "未登录或登录已过期"})
    if not auth_service.api_allowed(user, request.method, path):
        return JSONResponse(status_code=403, content={"detail": "无权限访问该功能"})
    request.state.user = user
    response = await call_next(request)
    # 滑动续签：直接复用本次已验签的 user 与 exp_ts，避免二次 HMAC/JSON/DB 校验
    try:
        if response.status_code < 400 and exp_ts and not getattr(request.state, "skip_sliding_refresh", False):
            now_ts = auth_service.time.time()
            if (exp_ts - now_ts) <= TOKEN_REFRESH_THRESHOLD_SECONDS and (exp_ts + auth_service.TOKEN_REFRESH_GRACE_SECONDS) >= now_ts:
                response.headers["X-New-Token"] = auth_service.create_token(user)
    except Exception:
        pass
    return response


@app.middleware("http")
async def audit_guard(request, call_next):
    """敏感操作审计留痕（BE-04：卸载至线程池执行，避免阻塞事件循环）。"""
    response = await call_next(request)
    try:
        path = request.url.path
        if path.startswith("/api/") and audit_service.should_audit(request.method, path):
            user = getattr(request.state, "user", None) or {}
            await run_in_threadpool(
                audit_service.log,
                user.get("username", ""),
                user.get("role", ""),
                request.method,
                path,
                str(request.url.query or "")[:500],
                response.status_code,
                _client_ip(request),
            )
    except Exception as ex:
        print(f"[ERROR] audit_guard: {ex}", file=sys.stderr, flush=True)
    return response


# CORS 可配置（BE-09/FE-05）：默认空=同源，显式暴露 X-New-Token 与 Content-Disposition
_RAW_CORS = os.environ.get("QRZD_CORS_ORIGINS", "").strip()
_CORS_ORIGINS = [o.strip() for o in _RAW_CORS.split(",") if o.strip()]
_ALLOW_WILDCARD = "*" in _CORS_ORIGINS
if _CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_CORS_ORIGINS,
        allow_credentials=not _ALLOW_WILDCARD,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-New-Token", "Content-Disposition"],
    )


# 输出目录（与 core_service 探测结果一致）
TAX_OUTPUT_DIR = core_service.TAX_OUTPUT_DIR
DETAIL_OUTPUT_DIR = core_service.DETAIL_OUTPUT_DIR
MERGED_SUBDIR = getattr(core_service, "MERGED_SUBDIR", "双渠道合并对账单")

# ==============================================================================
# 任务输出打包：每次执行任务后，把本次新增/更新的输出文件打包成一个 zip 方便下载
#   存放于 <输出目录>/_packages/<模块>/，普通文件列表不展示该目录
# ==============================================================================
PACKAGE_DIRNAME = "_packages"
PACKAGE_MAX_KEEP = 30  # 每个模块最多保留最近 30 个任务打包文件
PACKAGE_MODULE_LABELS = {
    "tax": "税局报送",
    "detail": "商户明细对账",
    "finance": "财务对账导出",
}


def _fmt_size(n):
    n = int(n or 0)
    if n < 1024:
        return f"{n} B"
    if n < 1048576:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1048576:.1f} MB"


def _snapshot_output_files(base_dir):
    """扫描输出目录当前文件签名 {相对路径: (mtime_ns, size)}；排除打包目录与软链。"""
    snap = {}
    if not base_dir or not os.path.isdir(base_dir):
        return snap
    base_real = os.path.realpath(base_dir)
    for root, dirs, filenames in os.walk(base_dir, followlinks=False):
        dirs[:] = [d for d in dirs if d != PACKAGE_DIRNAME and not os.path.islink(os.path.join(root, d))]
        for fn in filenames:
            full = os.path.join(root, fn)
            if os.path.islink(full):
                continue
            try:
                real = os.path.realpath(full)
                if os.path.commonpath([base_real, real]) != base_real:
                    continue
                st = os.stat(full)
            except (OSError, ValueError):
                continue
            rel = os.path.relpath(full, base_dir).replace("\\", "/")
            snap[rel] = (st.st_mtime_ns, st.st_size)
    return snap


def _prune_packages(pkg_dir, keep=None):
    """仅保留最近 keep 个打包文件，避免长期运行占满磁盘。"""
    if keep is None:
        keep = PACKAGE_MAX_KEEP
    try:
        zips = [os.path.join(pkg_dir, f) for f in os.listdir(pkg_dir) if f.lower().endswith(".zip")]
        zips.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for old in zips[keep:]:
            try:
                os.remove(old)
            except OSError:
                pass
    except OSError:
        pass


def package_task_outputs(module, base_dir, before_snap, log=None):
    """把本次任务新增/更新的输出文件打包为一个 zip。

    返回打包结果 dict（name/rel_path/size/file_count/mtime/category/module）；
    本次没有文件变更时返回 None。
    """
    after_snap = _snapshot_output_files(base_dir)
    changed = sorted(rel for rel, sig in after_snap.items() if before_snap.get(rel) != sig)
    if not changed:
        return None
    pkg_dir = os.path.join(base_dir, PACKAGE_DIRNAME, module)
    os.makedirs(pkg_dir, exist_ok=True)
    label = PACKAGE_MODULE_LABELS.get(module, module)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{label}_{stamp}.zip"
    zip_path = os.path.join(pkg_dir, name)
    seq = 1
    while os.path.exists(zip_path):
        seq += 1
        name = f"{label}_{stamp}_{seq}.zip"
        zip_path = os.path.join(pkg_dir, name)
    tmp_path = zip_path + ".part"
    base_real = os.path.realpath(base_dir)
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel in changed:
                full = os.path.join(base_dir, *rel.split("/"))
                if os.path.islink(full):
                    continue
                try:
                    real = os.path.realpath(full)
                    if os.path.commonpath([base_real, real]) != base_real:
                        continue
                except ValueError:
                    continue
                if os.path.isfile(full):
                    zf.write(full, rel)
        os.replace(tmp_path, zip_path)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise
    st = os.stat(zip_path)
    _prune_packages(pkg_dir)
    info = {
        "name": name,
        "rel_path": f"{PACKAGE_DIRNAME}/{module}/{name}",
        "size": st.st_size,
        "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        "file_count": len(changed),
        "module": module,
        "category": "tax" if module == "tax" else "detail",
    }
    if log:
        log(f"[打包] 本次任务输出 {len(changed)} 个文件，已打包为 {name}（{_fmt_size(st.st_size)}），可在右侧「打包下载」中一次下载")
    return info


def _package_after_task(module, base_dir, before_snap):
    """任务结束后的打包兜底：打包失败不影响任务结果与已生成文件。"""
    try:
        info = package_task_outputs(module, base_dir, before_snap, log=_task_log)
        if info is None:
            _task_log("[打包] 本次任务未产生新的输出文件，未生成打包文件")
    except Exception as ex:
        _task_log(f"[WARN] 输出文件打包失败（不影响已生成文件，可逐个下载）: {ex}", "WARN")


# ==============================================================================
# 全局任务状态（单任务互斥，前端轮询）
# ==============================================================================
class TaskState:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.running = False
            self.status_text = "系统就绪，请选择业务模块开始执行"
            self.progress = 0.0
            self.indeterminate = False
            self.success = None
            self.logs = deque(maxlen=2000)
            self._log_seq = 0

    def try_start(self, status_text: str, indeterminate: bool = True) -> bool:
        """原子检查并置位 running，消除 TOCTOU 并发竞态（P1-04）。"""
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.status_text = status_text
            self.progress = 0.0
            self.indeterminate = indeterminate
            self.success = None
            self._log_seq += 1
            return True

    def finish(self, status_text: str, success: bool):
        with self._lock:
            self.running = False
            self.status_text = status_text
            self.progress = 1.0 if success else 0.0
            self.indeterminate = False
            self.success = success

    def finish_if_running(self, status_text: str, success: bool):
        """任务线程退出兜底：若仍处于 running 状态则原子释放锁，避免永久卡死。"""
        with self._lock:
            if not self.running:
                return
            self.running = False
            self.status_text = status_text
            self.progress = 1.0 if success else 0.0
            self.indeterminate = False
            self.success = success

    def log(self, msg, level="INFO"):
        with self._lock:
            self._log_seq += 1
            self.logs.append({
                "id": self._log_seq,
                "time": datetime.now().strftime("%H:%M:%S"),
                "msg": str(msg),
                "level": str(level).upper(),
            })

    def update_progress(self, cur, total, text):
        with self._lock:
            pct = round(cur / total, 2) if total and total > 0 else 0.0
            self.progress = pct
            self.indeterminate = False
            self.status_text = f"{text} ({int(pct * 100)}%)"

    def snapshot(self, after_id: int = 0):
        with self._lock:
            return {
                "running": self.running,
                "status_text": self.status_text,
                "progress": self.progress,
                "indeterminate": self.indeterminate,
                "success": self.success,
                "logs": [l for l in self.logs if l["id"] > after_id],
                "log_count": len(self.logs),
            }

    def clear_logs(self):
        with self._lock:
            self.logs = deque(maxlen=2000)


TASK = TaskState()


def _task_log(msg, level="INFO"):
    """传给 core_service 的 log 回调，自动识别 [SUCCESS]/[ERROR]/[WARN] 级别。"""
    text = str(msg)
    lvl = level
    if "[SUCCESS]" in text or "成功" in text or "完成" in text or "完毕" in text:
        lvl = "SUCCESS"
    elif "[ERROR]" in text or "出错" in text or "异常" in text or "失败" in text:
        lvl = "ERROR"
    elif "[WARN]" in text or "警告" in text:
        lvl = "WARN"
    TASK.log(text, lvl)


def _task_progress(cur, total, text):
    TASK.update_progress(cur, total, text)


# ==============================================================================
# 工具：快捷周期计算（与客户端 app_flet.py 完全一致）
# ==============================================================================
def build_periods():
    now = datetime.now()
    first_curr = now.replace(day=1)
    last_month_end = first_curr - relativedelta(days=1)
    last_month_start = last_month_end.replace(day=1)

    def label_m(s, e):
        return f"{s.year}年 {s.month:02d}月 ({s.strftime('%m-%d')} ~ {e.strftime('%m-%d')})"

    def val_m(s, e):
        return (s.strftime("%Y-%m-%d 00:00:00"), e.strftime("%Y-%m-%d 23:59:59"))

    periods = []
    # 1. 上一个月（默认）
    periods.append({
        "label": label_m(last_month_start, last_month_end),
        "start": val_m(last_month_start, last_month_end)[0],
        "end": val_m(last_month_start, last_month_end)[1],
        "default": True,
    })

    # 2. 上一季度 / 当前季度
    q_ranges = {
        1: (1, 1, 3, 31, "第一季度"),
        2: (4, 1, 6, 30, "第二季度"),
        3: (7, 1, 9, 30, "第三季度"),
        4: (10, 1, 12, 31, "第四季度"),
    }
    curr_q = (now.month - 1) // 3 + 1
    last_q = 4 if curr_q == 1 else curr_q - 1
    last_q_year = now.year - 1 if curr_q == 1 else now.year

    def add_quarter(year, q):
        sm, sd, em, ed, qname = q_ranges[q]
        lbl = f"{year}年 {qname} ({sm:02d}-{sd:02d} ~ {em:02d}-{ed:02d})"
        periods.append({
            "label": lbl,
            "start": f"{year}-{sm:02d}-{sd:02d} 00:00:00",
            "end": f"{year}-{em:02d}-{ed:02d} 23:59:59",
            "default": False,
        })

    add_quarter(last_q_year, last_q)
    add_quarter(now.year, curr_q)

    # 3. 前推月份（上上月、上上上月等，共追加 4 个月）
    seen = {p["label"] for p in periods}
    for offset in range(2, 6):
        m_start = (first_curr - relativedelta(months=offset)).replace(day=1)
        _, max_days = calendar.monthrange(m_start.year, m_start.month)
        m_end = m_start.replace(day=max_days)
        lbl = label_m(m_start, m_end)
        if lbl not in seen:
            seen.add(lbl)
            start, end = val_m(m_start, m_end)
            periods.append({"label": lbl, "start": start, "end": end, "default": False})

    periods.append({"label": "自定义时间范围", "start": None, "end": None, "default": False})
    return periods


# 渠道显示名：同一商户名称可能同时存在于农行与连连，展示商户时必须带渠道标识
CHANNEL_LABELS = {"abc": "农行", "llpay": "连连"}


def merchant_display_label(name, channel):
    return f"{name}（{CHANNEL_LABELS.get(channel, channel or '未知渠道')}）"


# 商户映射缓存：{显示标签: {'id':..., 'channel': 'abc'|'llpay', ...}}
# 标签 = 商户名 +（渠道），避免同名商户在农行/连连互相覆盖
_MERCHANT_CACHE_LOCK = threading.Lock()
_MERCHANT_CACHE_TTL_SECONDS = 300
_MERCHANT_CACHE = {
    "abc": [], "llpay": [], "mapping": {}, "merchants": [], "items": [],
    "counts": {"abc": 0, "llpay": 0, "total": 0}, "loaded_at": None,
}


def _copy_merchant_cache():
    with _MERCHANT_CACHE_LOCK:
        return {
            "abc": list(_MERCHANT_CACHE["abc"]),
            "llpay": list(_MERCHANT_CACHE["llpay"]),
            "mapping": {k: dict(v) for k, v in _MERCHANT_CACHE["mapping"].items()},
            "merchants": list(_MERCHANT_CACHE["merchants"]),
            "items": [dict(x) for x in _MERCHANT_CACHE["items"]],
            "counts": dict(_MERCHANT_CACHE["counts"]),
            "loaded_at": _MERCHANT_CACHE["loaded_at"],
        }


def load_merchant_mapping(force=False):
    now = datetime.now()
    with _MERCHANT_CACHE_LOCK:
        loaded_at = _MERCHANT_CACHE["loaded_at"]
        if (
            not force
            and loaded_at is not None
            and (now - loaded_at).total_seconds() < _MERCHANT_CACHE_TTL_SECONDS
        ):
            has_cache = True
        else:
            has_cache = False
    if has_cache:
        return _copy_merchant_cache()
    try:
        abc = core_service.get_abc_merchants() or []
        ll = core_service.get_llpay_merchants() or []
    except Exception as ex:
        print(f"[WARN] load_merchant_mapping: DB 加载失败，保留陈旧缓存: {ex}", file=sys.stderr, flush=True)
        return _copy_merchant_cache()
    mapping = {}
    items = []
    by_name = {}  # 商户名 -> {'abc': id, 'llpay': id}，用于生成「双渠道」合并导出项
    for channel, rows in (("abc", abc), ("llpay", ll)):
        for row in rows:
            name = (row.get("merchant_name") or "").strip()
            mid = row.get("merchant_id")
            if not name:
                continue
            by_name.setdefault(name, {})[channel] = mid
            label = merchant_display_label(name, channel)
            # 同一渠道内若重名（不同商户号），补上商户号避免选项冲突
            if label in mapping:
                label = f"{name}（{CHANNEL_LABELS[channel]}-{mid}）"
            info = {
                "id": mid,
                "channel": channel,
                "channel_label": CHANNEL_LABELS[channel],
                "name": name,
                "label": label,
            }
            mapping[label] = info
            items.append(info)

    # 同一商户名称同时存在于农行与连连时，额外提供「农行+连连」合并导出项
    for name, ids in by_name.items():
        if ids.get("abc") and ids.get("llpay"):
            label = f"{name}（农行+连连）"
            info = {
                "id": f"{ids['abc']},{ids['llpay']}",
                "channel": "both",
                "channel_label": "农行+连连",
                "name": name,
                "label": label,
                "ids": {"abc": ids["abc"], "llpay": ids["llpay"]},
            }
            mapping[label] = info
            items.append(info)

    _CHANNEL_ORDER = {"abc": 0, "llpay": 1, "both": 2}
    items.sort(key=lambda x: (x["name"], _CHANNEL_ORDER.get(x["channel"], 9)))

    with _MERCHANT_CACHE_LOCK:
        _MERCHANT_CACHE["abc"] = abc
        _MERCHANT_CACHE["llpay"] = ll
        _MERCHANT_CACHE["mapping"] = mapping
        _MERCHANT_CACHE["merchants"] = [x["label"] for x in items]
        _MERCHANT_CACHE["items"] = items
        _MERCHANT_CACHE["counts"] = {
            "abc": sum(1 for x in items if x["channel"] == "abc"),
            "llpay": sum(1 for x in items if x["channel"] == "llpay"),
            "both": sum(1 for x in items if x["channel"] == "both"),
            "total": len(items),
        }
        _MERCHANT_CACHE["loaded_at"] = datetime.now() if (abc or ll) else None
    return _copy_merchant_cache()


# ==============================================================================
# 请求模型
# ==============================================================================
class TaskRequest(BaseModel):
    start_date: str
    end_date: str
    # 税局模块
    mode: Optional[str] = "all"          # all | abc | ll | merge
    # 商户明细模块
    merchant_name: Optional[str] = None
    merge: Optional[bool] = True
    # 财务模块
    finance_selection: Optional[str] = None
    split_by_month: Optional[bool] = True


# ==============================================================================
# 认证接口
# ==============================================================================
class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def api_login(req: LoginRequest, request: Request):
    ip = _client_ip(request)
    if len(req.password or "") > auth_service.MAX_PASSWORD_LEN:
        auth_service.record_login_result(ip, req.username, False)
        request.state.user = {"username": str(req.username or "").strip().lower()[:64], "role": ""}
        raise HTTPException(status_code=401, detail="账号或密码错误")
    if not auth_service.check_login_rate_limit(ip, req.username):
        request.state.user = {"username": str(req.username or "").strip().lower()[:64], "role": ""}
        raise HTTPException(status_code=429, detail="登录失败次数过多，请 5 分钟后再试")
    user, reason = auth_service.authenticate_detail(req.username, req.password)
    auth_service.record_login_result(ip, req.username, bool(user))
    if not user:
        request.state.user = {"username": str(req.username or "").strip().lower()[:64], "role": ""}
        if reason == auth_service.AUTH_DISABLED:
            raise HTTPException(status_code=403, detail="账号已禁用，请联系管理员")
        if reason == auth_service.AUTH_UNAVAILABLE:
            raise HTTPException(status_code=503, detail="认证服务暂时不可用，请稍后重试")
        raise HTTPException(status_code=401, detail="账号或密码错误")
    token = auth_service.create_token(user)
    request.state.user = {"username": user.get("username", ""), "role": user.get("role", "")}
    return {"ok": True, "token": token, "user": auth_service.sanitize_public_user(user)}


@app.get("/api/auth/me")
def api_me(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    return {"ok": True, "user": auth_service.sanitize_public_user(user)}


@app.post("/api/auth/logout")
def api_logout(request: Request):
    """BE-05：登出时吊销当前 token 的 jti。"""
    auth_header = request.headers.get("authorization", "")
    request.state.skip_sliding_refresh = True
    if auth_header.lower().startswith("bearer "):
        auth_service.revoke_token_jti(auth_header[7:].strip())
    return {"ok": True}


@app.post("/api/auth/refresh")
def api_refresh(request: Request):
    """token 续签：仅支持 Authorization: Bearer <token> 请求头（允许已过期但在宽限期内的旧 token）。

    返回 401 表示 token 无效 / 超出宽限期 / 账号已失效，需要重新登录。
    """
    token = ""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="缺少续签凭据")
    try:
        new_token, user, reason = auth_service.refresh_token_with_user(token)
    except auth_service.AuthUnavailableError:
        raise HTTPException(status_code=503, detail="认证服务暂不可用，请稍后重试")
    if not new_token:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    if user:
        request.state.user = {"username": user.get("username", ""), "role": user.get("role", "")}
    return {
        "ok": True,
        "token": new_token,
        "expires_in": auth_service.TOKEN_TTL_SECONDS,
        "exp": auth_service.token_exp(new_token),
        "user": auth_service.sanitize_public_user(user),
    }


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class UserCreateRequest(BaseModel):
    username: str
    display_name: Optional[str] = ""
    password: str
    is_superadmin: bool = False
    status: int = 1
    menu_permissions: list = []
    remark: Optional[str] = ""


class UserUpdateRequest(BaseModel):
    username: Optional[str] = None
    display_name: Optional[str] = None
    is_superadmin: Optional[bool] = None
    status: Optional[int] = None
    menu_permissions: Optional[list] = None
    remark: Optional[str] = None


class UserResetPasswordRequest(BaseModel):
    new_password: str


@app.post("/api/auth/change-password")
def api_change_password(req: ChangePasswordRequest, request: Request):
    """当前登录用户自助修改密码，吊销旧 Token 并签发新 Token。"""
    actor = getattr(request.state, "user", None)
    if not actor:
        raise HTTPException(status_code=401, detail="未登录")
    if len(req.old_password or "") > auth_service.MAX_PASSWORD_LEN:
        raise HTTPException(status_code=400, detail="原密码错误")
    auth_header = request.headers.get("authorization", "")
    old_token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    try:
        updated_user = user_service.change_own_password(actor, req.old_password, req.new_password)
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except LookupError as ex:
        raise HTTPException(status_code=404, detail=str(ex))
    request.state.skip_sliding_refresh = True
    new_token = auth_service.create_token(updated_user)
    if old_token:
        auth_service.revoke_token_jti(old_token)
    return {
        "ok": True,
        "token": new_token,
        "user": auth_service.sanitize_public_user(updated_user),
    }


@app.get("/api/users")
def api_users_list(
    q: Optional[str] = Query("", max_length=100),
    status: Optional[str] = Query(None, max_length=16, pattern="^(|0|1)$"),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
):
    """用户列表与菜单权限目录。"""
    try:
        data = user_service.list_users(q=q or "", status=status, page=page, page_size=page_size)
        return {"ok": True, **data}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.post("/api/users")
def api_users_create(req: UserCreateRequest, request: Request):
    """开通新独立账号（写审计日志，严禁记录明文密码）。"""
    actor = getattr(request.state, "user", None) or {}
    try:
        item = user_service.create_user(actor, req.model_dump())
        return {"ok": True, "item": item}
    except user_service.ConflictError as ex:
        raise HTTPException(status_code=409, detail=str(ex))
    except PermissionError as ex:
        raise HTTPException(status_code=403, detail=str(ex))
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.put("/api/users/{user_id}")
def api_users_update(req: UserUpdateRequest, request: Request, user_id: int = Path(..., ge=1)):
    """编辑用户信息、启禁用与菜单权限。"""
    actor = getattr(request.state, "user", None) or {}
    try:
        actor_name = str(actor.get("username") or "").strip().lower()
        item = user_service.update_user(actor, user_id, req.model_dump(exclude_unset=True))
        resp = {"ok": True, "item": item}
        # 若修改了当前登录账号自身的登录名，先查询解包并签发新 token，再吊销旧 token
        if actor.get("id") and int(actor.get("id")) == int(user_id) and str(item.get("username") or "").strip().lower() != actor_name:
            auth_header = request.headers.get("authorization", "")
            old_token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
            row, err = auth_service._get_cached_user_row(item["username"], use_cache=False)
            if err is None and row:
                new_user = auth_service._row_to_user(row)
                request.state.skip_sliding_refresh = True
                resp["token"] = auth_service.create_token(new_user)
                resp["user"] = auth_service.sanitize_public_user(new_user)
                if old_token:
                    auth_service.revoke_token_jti(old_token)
        return resp
    except user_service.ConflictError as ex:
        raise HTTPException(status_code=409, detail=str(ex))
    except PermissionError as ex:
        raise HTTPException(status_code=403, detail=str(ex))
    except LookupError as ex:
        raise HTTPException(status_code=404, detail=str(ex))
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.post("/api/users/{user_id}/reset-password")
def api_users_reset_password(req: UserResetPasswordRequest, request: Request, user_id: int = Path(..., ge=1)):
    """管理员重置指定账号密码（旧 Token 自动失效）。"""
    actor = getattr(request.state, "user", None) or {}
    try:
        data = user_service.reset_password(actor, user_id, req.new_password)
        return {"ok": True, **data}
    except PermissionError as ex:
        raise HTTPException(status_code=403, detail=str(ex))
    except LookupError as ex:
        raise HTTPException(status_code=404, detail=str(ex))
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.delete("/api/users/{user_id}")
def api_users_delete(request: Request, user_id: int = Path(..., ge=1)):
    """删除指定账号（禁止删除内置 admin、自身或最后一个启用态超管）。"""
    actor = getattr(request.state, "user", None) or {}
    try:
        data = user_service.delete_user(actor, user_id)
        return {"ok": True, **data}
    except PermissionError as ex:
        raise HTTPException(status_code=403, detail=str(ex))
    except LookupError as ex:
        raise HTTPException(status_code=404, detail=str(ex))
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


# ==============================================================================
# 基础接口
# ==============================================================================
@app.get("/api/health")
def health(deep: int = Query(0)):
    res = {"ok": True, "time": datetime.now().isoformat()}
    if deep:
        try:
            conn = core_service.get_db_connection(core_service.DB_CONFIG)
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok")
                    cur.fetchone()
            finally:
                conn.close()
            res["db"] = True
        except Exception as ex:
            res["ok"] = False
            res["db"] = False
            res["db_error"] = type(ex).__name__
            return JSONResponse(status_code=503, content=res)
    return res


@app.get("/api/periods")
def api_periods():
    return {"periods": build_periods()}


@app.get("/api/config")
def api_config():
    return {
        "finance_merchants": core_service.FINANCE_FIXED_MERCHANTS,
        "merged_subdir": MERGED_SUBDIR,
        "can_open_dir": sys.platform == "win32",
    }


@app.get("/api/merchants")
def api_merchants(refresh: bool = Query(False)):
    """商户列表：按「商户名（渠道）」展示，农行与连连的同名商户分别列出"""
    data = load_merchant_mapping(force=refresh)
    names = data["merchants"]
    return {
        "ok": True,
        "count": len(names),
        "counts": data["counts"],
        "merchants": names,
        "mapping": data["mapping"],
        "items": data["items"],
    }


# ==============================================================================
# 运营数据统计接口（运营数据中心看板）
# ==============================================================================
@app.get("/api/stats/overview")
def api_stats_overview():
    """核心运营指标概览：今日/本月/累计 + 活跃用户 + 商户数 + 退款"""
    try:
        return {"ok": True, "data": stats_service.get_overview()}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="统计查询失败，请稍后重试")


@app.get("/api/stats/trend")
def api_stats_trend(days: int = Query(30, ge=1, le=90), unit: str = Query("day", max_length=32, pattern="^(day|month)$")):
    """订单趋势：按日/按月"""
    try:
        return {"ok": True, "data": stats_service.get_trend(days=days, unit=unit)}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="趋势查询失败，请稍后重试")


@app.get("/api/stats/channels")
def api_stats_channels():
    """渠道占比"""
    try:
        return {"ok": True, "data": stats_service.get_channel_distribution()}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="渠道统计失败，请稍后重试")


@app.get("/api/stats/top-merchants")
def api_stats_top_merchants(limit: int = Query(10, ge=1, le=30)):
    """商户交易排行"""
    try:
        return {"ok": True, "data": stats_service.get_top_merchants(limit=limit)}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="商户排行查询失败，请稍后重试")


@app.get("/api/stats/hourly")
def api_stats_hourly():
    """今日24小时订单分布"""
    try:
        return {"ok": True, "data": stats_service.get_hourly_distribution()}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="小时分布查询失败，请稍后重试")


# ==============================================================================
# 运营分析接口（经营/商品/用户/区域/渠道/大屏）—— 运营 + 管理员
# ==============================================================================
def _validated_range(start: Optional[str], end: Optional[str]):
    """统一校验统计与分页接口的 start/end 入参，非法返回 HTTP 400。"""
    try:
        stats_service.validate_date_range_params(start, end)
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/analytics/business")
def api_analytics_business(days: int = Query(180, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_business_analytics(days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="经营分析查询失败，请稍后重试")


@app.get("/api/analytics/annual")
def api_analytics_annual():
    try:
        return {"ok": True, "data": stats_service.get_annual_analytics()}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="年度对比查询失败，请稍后重试")


@app.get("/api/analytics/product")
def api_analytics_product(days: int = Query(90, ge=1, le=1095), limit: int = Query(10, ge=1, le=50), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_product_analytics(days, limit, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="商品分析查询失败，请稍后重试")


@app.get("/api/analytics/own-magazines")
def api_analytics_own_magazines(days: int = Query(90, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_own_magazines_analytics(days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="自研杂志统计查询失败，请稍后重试")


@app.get("/api/analytics/user")
def api_analytics_user(days: int = Query(90, ge=1, le=1095), weeks: int = Query(8, ge=1, le=12), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_user_analytics(days, weeks, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="用户分析查询失败，请稍后重试")


@app.get("/api/analytics/user/frequency")
def api_analytics_user_frequency(
    days: int = Query(365, ge=1, le=1095),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    scope: str = Query("period", max_length=32),
):
    """用户下单次数分布（优先读快照实现秒开；支持 period/all）"""
    _validated_range(start, end)
    norm_scope = (scope or "").strip().lower()
    if norm_scope not in ("period", "all"):
        raise HTTPException(status_code=400, detail="scope 仅支持 period / all")
    try:
        return {"ok": True, "data": stats_service.get_user_order_frequency(days, start=start, end=end, scope=norm_scope)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="用户下单频次查询失败，请稍后重试")


@app.get("/api/analytics/region")
def api_analytics_region(days: int = Query(90, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_region_analytics(days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="区域分析查询失败，请稍后重试")


@app.get("/api/analytics/region/cities")
def api_analytics_region_cities(province_id: int = Query(..., ge=1), days: int = Query(90, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_region_cities(province_id, days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="城市下钻查询失败，请稍后重试")


@app.get("/api/analytics/channel")
def api_analytics_channel(days: int = Query(90, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_channel_analytics(days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="渠道与质量查询失败，请稍后重试")


@app.get("/api/analytics/screen")
def api_analytics_screen():
    try:
        return {"ok": True, "data": stats_service.get_screen_data()}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="大屏数据查询失败，请稍后重试")


# ==============================================================================
# 运营分析接口（P0 扩展：订阅续订 / 支付转化 / 学校）—— 运营 + 管理员
# ==============================================================================
@app.get("/api/analytics/subscription")
def api_analytics_subscription(days: int = Query(365, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    """订阅期满续订（账号口径）"""
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_subscription_analytics(days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="订阅续订查询失败，请稍后重试")


@app.get("/api/analytics/unrenewed")
def api_analytics_unrenewed(month: str = Query(..., max_length=16), limit: int = Query(200, ge=1, le=2000)):
    """某到期批次未续订账号名单（手机号脱敏）"""
    try:
        return {"ok": True, "data": stats_service.get_unrenewed_accounts(month, limit=limit)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="未续订名单查询失败，请稍后重试")


@app.get("/api/analytics/pay")
def api_analytics_pay(days: int = Query(90, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    """支付转化漏斗（下单口径）"""
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_pay_analytics(days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="支付转化查询失败，请稍后重试")


@app.get("/api/analytics/unpaid")
def api_analytics_unpaid(days: int = Query(90, ge=1, le=1095), limit: int = Query(30, ge=1, le=200), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    """未支付订单名单（手机号脱敏）"""
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_unpaid_orders(days, start=start, end=end, limit=limit)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="未支付名单查询失败，请稍后重试")


@app.get("/api/analytics/school")
def api_analytics_school(days: int = Query(90, ge=1, le=1095), limit: int = Query(20, ge=1, le=50), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    """学校排行（学校日宽表）"""
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_school_analytics(days, start=start, end=end, limit=limit)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="学校分析查询失败，请稍后重试")


@app.get("/api/analytics/school/detail")
def api_analytics_school_detail(school_id: int = Query(..., ge=1), days: int = Query(90, ge=1, le=1095), start: Optional[str] = Query(None, max_length=32), end: Optional[str] = Query(None, max_length=32)):
    """单校档案：汇总 + 日趋势 + 年级结构"""
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_school_detail(school_id, days, start=start, end=end)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except stats_service.SchoolNotFoundError as ex:
        raise HTTPException(status_code=404, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="单校档案查询失败，请稍后重试")


# ==============================================================================
# 「查看更多」统一分页接口
# ==============================================================================
@app.get("/api/stats/merchants")
def api_stats_merchants_page(
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
    channel: Optional[str] = Query("", max_length=32),
):
    try:
        return {"ok": True, "data": stats_service.get_merchants_page(page=page, page_size=page_size, q=q, channel=channel)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/stats/silent-merchants")
def api_stats_silent_merchants(
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
    channel: Optional[str] = Query("", max_length=32),
    level: Optional[str] = Query("", max_length=32),
    min_days: int = Query(30, ge=1, le=3650),
):
    """沉默商户监控：按最后有订单日期分级，支持筛选与分页。"""
    try:
        return {"ok": True, "data": stats_service.get_silent_merchants(
            page=page, page_size=page_size, q=q, channel=channel, level=level, min_days=min_days)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/analytics/schools")
def api_analytics_schools_page(
    days: int = Query(90, ge=1, le=1095),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_schools_page(days=days, start=start, end=end, page=page, page_size=page_size, q=q)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/analytics/product/rank")
def api_analytics_product_rank_page(
    dim: str = Query("pack", max_length=32),
    days: int = Query(90, ge=1, le=1095),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_product_rank_page(dim=dim, days=days, start=start, end=end, page=page, page_size=page_size, q=q)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/analytics/region/rank")
def api_analytics_region_rank_page(
    level: str = Query("province", max_length=32),
    province_id: Optional[int] = Query(None, ge=1),
    days: int = Query(90, ge=1, le=1095),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
):
    _validated_range(start, end)
    norm_level = (level or "").strip().lower()
    if norm_level not in ("province", "city"):
        raise HTTPException(status_code=400, detail="level 仅支持 province / city")
    try:
        return {"ok": True, "data": stats_service.get_region_page(level=norm_level, province_id=province_id, days=days, start=start, end=end, page=page, page_size=page_size, q=q)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/analytics/subscription/schools")
def api_analytics_subscription_schools_page(
    days: int = Query(365, ge=1, le=1095),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_subscription_schools_page(days=days, start=start, end=end, page=page, page_size=page_size, q=q)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/analytics/unpaid/page")
def api_analytics_unpaid_page(
    days: int = Query(90, ge=1, le=1095),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
):
    _validated_range(start, end)
    try:
        return {"ok": True, "data": stats_service.get_unpaid_orders_page(days=days, start=start, end=end, page=page, page_size=page_size, q=q)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@app.get("/api/analytics/unrenewed/page")
def api_analytics_unrenewed_page(
    month: str = Query(..., max_length=16),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
):
    try:
        return {"ok": True, "data": stats_service.get_unrenewed_accounts_page(month=month, page=page, page_size=page_size, q=q)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))


# ==============================================================================
# 明细 Excel 导出（经营/商品/用户/区域/渠道 + 订阅/支付/未支付/学校/未续订）
# ==============================================================================
@app.get("/api/export/{topic}")
def api_export(
    topic: str,
    days: int = Query(90, ge=1, le=1095),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    month: Optional[str] = Query(None, max_length=16),
    q: Optional[str] = Query("", max_length=100),
    channel: Optional[str] = Query("", max_length=32),
    level: Optional[str] = Query("", max_length=32),
    min_days: int = Query(30, ge=1, le=3650),
    status: Optional[str] = Query("", max_length=32),
    group_id: Optional[int] = Query(None, ge=1),
    granularity: Optional[str] = Query("semester", max_length=16),
    period: Optional[str] = Query("all", max_length=32),
):
    try:
        content, filename = export_service.build_export(
            topic, days=days, start=start, end=end, month=month,
            q=q or "", channel=channel or "", level=level or "", min_days=min_days,
            status=status or "", group_id=group_id,
            granularity=granularity or "semester", period=period or "all",
        )
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except export_service.ExportBusyError as ex:
        raise HTTPException(status_code=429, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="导出失败，请稍后重试")
    headers = {"Content-Disposition": _content_disposition(filename)}
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


# ==============================================================================
# 定时任务状态（仅管理员）
# ==============================================================================
@app.get("/api/scheduler/status")
def api_scheduler_status():
    return {"ok": True, "data": scheduler_mod.status()}


# ==============================================================================
# 平台工程接口：数据质量 / 报表订阅 / 审计日志
# ==============================================================================
@app.get("/api/dq/latest")
def api_dq_latest():
    """最近一次数据质量校验结果（宽表 vs 明细对账）"""
    try:
        return {"ok": True, "data": dq_mod.latest()}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="数据质量查询失败，请稍后重试")


@app.post("/api/dq/run")
def api_dq_run(day: Optional[str] = Query(None, max_length=32)):
    """手动触发一次数据质量校验（默认昨日）"""
    try:
        return {"ok": True, "data": dq_mod.run_checks(day)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except dq_mod.DqBusyError as ex:
        raise HTTPException(status_code=429, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="数据质量校验失败，请稍后重试")


class ReportRequest(BaseModel):
    kind: Optional[str] = "weekly"  # weekly | monthly


@app.get("/api/reports/list")
def api_reports_list():
    """已生成的经营周报/月报文件列表"""
    return {"ok": True, "reports": report_service.list_reports()}


@app.post("/api/reports/generate")
def api_reports_generate(req: ReportRequest):
    """手动生成经营周报/月报（Excel 多 Sheet，落盘 backend/reports/）"""
    kind = ("weekly" if req.kind is None else req.kind).strip().lower()
    if kind not in ("weekly", "monthly"):
        raise HTTPException(status_code=400, detail="kind 仅支持 weekly / monthly")
    try:
        return {"ok": True, "data": report_service.generate(kind)}
    except report_service.ReportBusyError as ex:
        raise HTTPException(status_code=429, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="报表生成失败，请稍后重试")


@app.get("/api/reports/download")
def api_reports_download(file: str = Query(..., max_length=256)):
    """下载已生成的经营报表"""
    try:
        path = report_service.report_path(file)
    except ValueError as ex:
        msg = str(ex)
        code = 404 if "不存在" in msg else 400
        raise HTTPException(status_code=code, detail=msg)
    headers = {"Content-Disposition": _content_disposition(os.path.basename(path))}
    return FileResponse(path, headers=headers)


@app.get("/api/audit/recent")
def api_audit_recent(limit: int = Query(100, ge=1, le=500)):
    """最近的敏感操作审计日志（仅管理员）"""
    return {"ok": True, "logs": audit_service.recent(limit=limit)}


@app.get("/api/audit/page")
def api_audit_page(
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(20, ge=1, le=200),
    q: Optional[str] = Query("", max_length=100),
    method: Optional[str] = Query("", max_length=32),
    status_min: Optional[int] = Query(None, ge=100, le=599),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
):
    """审计日志分页查询（仅管理员）"""
    _validated_range(start, end)
    norm_method = (method or "").strip().upper()
    if norm_method not in ("", "WRITE", "GET", "POST", "PUT", "PATCH", "DELETE"):
        raise HTTPException(status_code=400, detail="method 仅支持 WRITE / GET / POST / PUT / PATCH / DELETE")
    try:
        data = audit_service.page(
            page_num=page, page_size=page_size, q=q,
            method=norm_method, status_min=status_min, start=start, end=end,
        )
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    return {"ok": True, "data": data}


# ==============================================================================
# P1 / P2：目标管理 / 预警中心 / 销量预测 / RFM 分层
# ==============================================================================
@app.get("/api/targets")
def api_targets_get(month: Optional[str] = Query(None, max_length=16)):
    """月度目标完成进度（本月实际 vs 目标，含时间进度与线性预测）"""
    try:
        return {"ok": True, "data": stats_service.get_target_progress(month)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="目标进度查询失败，请稍后重试")


# 目标值上限：与 MySQL DECIMAL 精度匹配，避免超限值落库溢出
TARGET_VALUE_LIMITS = {"orders": 10 ** 9, "gmv": 10 ** 12}


class TargetRequest(BaseModel):
    month: Optional[str] = None
    orders: Optional[float] = None
    gmv: Optional[float] = None

    @field_validator("orders", "gmv", mode="before")
    @classmethod
    def _validate_target_value(cls, v, info):
        if v is None:
            return None
        if isinstance(v, bool):
            raise ValueError("目标值不能为布尔值")
        try:
            fv = float(v)
        except (TypeError, ValueError):
            raise ValueError("目标值必须为数字")
        if not math.isfinite(fv):
            raise ValueError("目标值必须为有限数字")
        if fv <= 0:
            raise ValueError("目标值必须大于 0")
        if info.field_name == "orders" and not fv.is_integer():
            raise ValueError("订单数目标值必须为整数")
        limit = TARGET_VALUE_LIMITS.get(info.field_name, 10 ** 12)
        if fv > limit:
            raise ValueError(f"目标值超出上限（{info.field_name} <= {limit}）")
        return fv


@app.post("/api/targets")
def api_targets_save(req: TargetRequest, request: Request):
    """设置/更新某月目标（订单数 / GMV，至少一个；操作留审计）"""
    user = getattr(request.state, "user", None) or {}
    try:
        data = stats_service.save_target(
            req.month,
            orders=req.orders,
            gmv=req.gmv,
            username=user.get("username", ""),
        )
        return {"ok": True, "data": data}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="目标保存失败，请稍后重试")


class FollowupRequest(BaseModel):
    entity_type: str
    entity_key: str
    entity_name: Optional[str] = ""
    status: str = "pending"
    assignee: Optional[str] = ""
    note: Optional[str] = ""


@app.get("/api/ops/followups")
def api_ops_followups_get(
    entity_type: str = Query(..., max_length=32),
    keys: str = Query("", max_length=16000),
):
    """批量查询异常对象当前跟进状态（最多 200 个 key，单条 IN 查询）。"""
    key_list = [k.strip() for k in str(keys or "").split(",") if k.strip()]
    try:
        return {"ok": True, "data": followup_service.get_followups_map(entity_type, key_list)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="跟进状态查询失败，请稍后重试")


@app.post("/api/ops/followups")
def api_ops_followups_save(req: FollowupRequest, request: Request):
    """保存或更新异常对象跟进状态，并写入流转日志与审计日志。"""
    user = getattr(request.state, "user", None) or {}
    try:
        data = followup_service.upsert_followup(
            req.entity_type,
            req.entity_key,
            entity_name=req.entity_name or "",
            status=req.status,
            assignee=req.assignee or "",
            note=req.note or "",
            operator=user.get("username", ""),
        )
        return {"ok": True, "data": data}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="跟进状态保存失败，请稍后重试")


@app.get("/api/ops/followups/history")
def api_ops_followups_history(
    entity_type: str = Query(..., max_length=32),
    entity_key: str = Query(..., max_length=256),
    limit: int = Query(30, ge=1, le=100),
):
    """查询指定异常对象的跟进历史流水。"""
    try:
        return {"ok": True, "data": followup_service.list_followup_history(entity_type, entity_key, limit=limit)}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="跟进历史查询失败，请稍后重试")


# ==============================================================================
# 组织渠道资金对账中心（纯只读：农行新版 + 连连分账口径）
# ==============================================================================
@app.get("/api/reconciliation/overview")
def api_reconciliation_overview(
    channel: str = Query("all", max_length=16),
    status: str = Query("all", max_length=16),
    q: str = Query("", max_length=100),
    sort_by: str = Query("available_balance", max_length=32),
    sort_dir: str = Query("desc", max_length=8),
    trend_months: int = Query(6, ge=1, le=24),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
):
    """查询组织渠道资金台账汇总、KPI 与图表数据（全量累计分账口径，支持后端分页）。"""
    try:
        return {"ok": True, "data": reconciliation_service.get_overview(
            channel=channel, status=status, q=q, sort_by=sort_by, sort_dir=sort_dir,
            trend_months=trend_months, page=page, page_size=page_size,
        )}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="资金对账汇总查询失败，请稍后重试")


@app.get("/api/reconciliation/withdrawals")
def api_reconciliation_withdrawals(
    group_id: Optional[int] = Query(None, ge=1),
    channel: str = Query("all", max_length=16),
    status: str = Query("all", max_length=16),
    q: str = Query("", max_length=100),
    start: Optional[str] = Query(None, max_length=32),
    end: Optional[str] = Query(None, max_length=32),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    """查询合并后的只读提款记录明细（农行新版 + 连连，账号脱敏）。"""
    try:
        return {"ok": True, "data": reconciliation_service.list_withdrawals(
            group_id=group_id, channel=channel, status=status, q=q, start=start, end=end,
            page=page, page_size=page_size,
        )}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="提款记录查询失败，请稍后重试")


@app.get("/api/reconciliation/groups/{group_id}")
def api_reconciliation_group_detail(
    group_id: int = Path(..., ge=0),
    channel: str = Query(..., max_length=16),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    """查询指定组织+渠道的资金恒等式明细与提款流水（纯只读）。"""
    try:
        return {"ok": True, "data": reconciliation_service.get_group_channel_detail(
            group_id=group_id, channel=channel, page=page, page_size=page_size,
        )}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="组织对账明细查询失败，请稍后重试")


@app.get("/api/reconciliation/periods")
def api_reconciliation_periods(
    granularity: str = Query("semester", max_length=16),
    period: str = Query("all", max_length=32),
    channel: str = Query("all", max_length=16),
    q: str = Query("", max_length=100),
    sort_by: str = Query("gross_gmv", max_length=32),
    sort_dir: str = Query("desc", max_length=8),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
):
    """查询每学期 / 每年各组织渠道总金额与同期结算汇总（纯只读分账口径，支持后端分页）。"""
    try:
        return {"ok": True, "data": reconciliation_service.get_period_settlement(
            granularity=granularity, period=period, channel=channel, q=q, sort_by=sort_by, sort_dir=sort_dir,
            page=page, page_size=page_size,
        )}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex))
    except Exception:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="周期结算汇总查询失败，请稍后重试")


@app.get("/api/analytics/alerts")
def api_analytics_alerts():
    """预警中心：GMV 突变 / 转化下滑 / 退款异常 / 沉默商户 / 续订低位 / 目标落后"""
    try:
        return {"ok": True, "data": stats_service.get_alerts()}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="预警查询失败，请稍后重试")


@app.get("/api/analytics/forecast")
def api_analytics_forecast(months: int = Query(3, ge=1, le=6)):
    """未来 N 个月销量预测（季节性同比外推）"""
    try:
        return {"ok": True, "data": stats_service.get_forecast(months)}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="销量预测查询失败，请稍后重试")


@app.get("/api/analytics/rfm")
def api_analytics_rfm(days: int = Query(365, ge=30, le=1095)):
    """RFM 客户分层（近 N 天下单账号）"""
    try:
        return {"ok": True, "data": stats_service.get_rfm_analysis(days)}
    except Exception as ex:
        traceback.print_exc(); raise HTTPException(status_code=500, detail="RFM 分析查询失败，请稍后重试")


# ==============================================================================
# 任务状态接口
# ==============================================================================
@app.get("/api/task/status")
def api_task_status(after_id: int = Query(0, ge=0)):
    return TASK.snapshot(after_id=after_id)


@app.post("/api/task/clear-logs")
def api_clear_logs():
    TASK.clear_logs()
    return {"ok": True}


_TASK_DATE_RE = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})(?: ([0-9]{2}):([0-9]{2}):([0-9]{2}))?$")


def _validate_task_dates(start_date, end_date):
    """后台任务日期入参同步校验：兼容 YYYY-MM-DD 与 YYYY-MM-DD HH:MM:SS，归一化为 YYYY-MM-DD。"""
    def parse(val, label):
        s = str(val or "").strip()
        m = _TASK_DATE_RE.match(s)
        if not m:
            raise HTTPException(status_code=400, detail=f"{label} 格式应为 YYYY-MM-DD")
        if m.group(2) is not None:
            hh, mm, ss = int(m.group(2)), int(m.group(3)), int(m.group(4))
            if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
                raise HTTPException(status_code=400, detail=f"{label} 时间部分不合法")
        try:
            return date.fromisoformat(m.group(1))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"{label} 不是合法日期")

    s = parse(start_date, "start_date")
    e = parse(end_date, "end_date")
    if s > e:
        raise HTTPException(status_code=400, detail="start_date 不能晚于 end_date")
    return s.isoformat(), e.isoformat()


logger = logging.getLogger("qrzd.task")


def _content_disposition(filename: str) -> str:
    """RFC 6266 下载响应头：同时提供 ASCII fallback filename 与 UTF-8 filename*。"""
    base = os.path.basename(str(filename or "download"))
    ascii_name = re.sub(r'[^A-Za-z0-9._-]', '_', base).strip('._') or "download"
    stem, ext = os.path.splitext(base)
    safe_ext = re.sub(r'[^A-Za-z0-9.]', '', ext)
    if safe_ext and not ascii_name.lower().endswith(safe_ext.lower()):
        ascii_name = f"download{safe_ext}"
    return f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(base)}'


def _log_task_exception(prefix: str):
    err_id = uuid.uuid4().hex[:8]
    logger.exception("%s [err_id=%s]", prefix, err_id)
    _task_log(f"{prefix}（错误编号: {err_id}），请联系管理员排查服务端日志", "ERROR")


def _start_task(status_text, target_fn, indeterminate=True):
    """统一任务启动器：原子加锁保证同一时刻只有一个任务运行（P1-04）。"""
    if not TASK.try_start(status_text, indeterminate=indeterminate):
        return False

    def runner():
        try:
            target_fn()
        except Exception:
            _log_task_exception("任务执行异常")
            TASK.finish("执行失败，请查看运行日志", False)
        finally:
            TASK.finish_if_running("任务未正常完成，请检查日志", False)

    try:
        threading.Thread(target=runner, daemon=True).start()
    except Exception:
        TASK.finish("任务线程启动失败", False)
        raise
    return True


# ---- 模块一：税局报送 -------------------------------------------------------
@app.post("/api/task/tax")
def api_task_tax(req: TaskRequest):
    req.start_date, req.end_date = _validate_task_dates(req.start_date, req.end_date)
    mode = (req.mode or "all").strip().lower()
    if mode not in ("all", "abc", "ll", "merge"):
        raise HTTPException(status_code=400, detail=f"不支持的任务模式: {mode}")

    status_map = {
        "all": "正在提取双渠道数据并生成税局报送表...",
        "abc": "正在生成农行税表...",
        "ll": "正在生成连连税表...",
        "merge": "正在执行报表合并...",
    }
    success_map = {
        "all": "税局报送表已生成并完成合并",
        "abc": "农行税表生成完成",
        "ll": "连连税表生成完成",
        "merge": "报表合并完成",
    }

    def job():
        _task_log("=" * 60)
        _task_log(f"启动税局报送任务 | 模式: {mode} | 申报时间: {req.start_date} ~ {req.end_date}")
        before = _snapshot_output_files(TAX_OUTPUT_DIR)
        ok = False
        try:
            if mode in ("all", "abc"):
                if core_service.generate_abc_identity(req.start_date, req.end_date, log=_task_log) is False:
                    raise RuntimeError("生成农行身份信息报送表失败")
                if core_service.generate_abc_income(req.start_date, req.end_date, log=_task_log) is False:
                    raise RuntimeError("生成农行收入信息报送表失败")
            if mode in ("all", "ll"):
                if core_service.generate_llpay_identity(req.start_date, req.end_date, log=_task_log) is False:
                    raise RuntimeError("生成连连身份信息报送表失败")
                if core_service.generate_llpay_income(req.start_date, req.end_date, log=_task_log) is False:
                    raise RuntimeError("生成连连收入信息报送表失败")
            if mode in ("all", "merge"):
                if core_service.merge_tax_reports(log=_task_log) is False:
                    raise RuntimeError("合并税局报送表失败")
            _task_log("税局报送表处理完成", "SUCCESS")
            ok = True
        except Exception:
            _log_task_exception("报税报表生成出错")
        finally:
            if ok:
                _package_after_task("tax", TAX_OUTPUT_DIR, before)
            TASK.finish(success_map.get(mode, "执行完成") if ok else "生成失败，请查看运行日志", ok)

    started = _start_task(status_map.get(mode, "正在处理税局报送..."), job)
    if not started:
        raise HTTPException(status_code=409, detail="已有任务正在运行，请等待完成")
    return {"ok": True, "task": "tax", "mode": mode}


def _resolve_detail_filters(target_info: Optional[dict], is_all: bool) -> tuple:
    """P0-02：返回 (run_abc, abc_filter, run_ll, ll_filter)，修复单渠道商户筛选恒为空串缺陷。"""
    if is_all:
        return True, "", True, ""
    if not target_info:
        raise ValueError("未找到目标商户映射信息")
    ch = str(target_info.get("channel") or "").strip().lower()
    if ch == "abc":
        mid = str(target_info.get("id") or "").strip()
        if not mid:
            raise ValueError("农行商户号为空")
        return True, mid, False, ""
    if ch == "llpay":
        mid = str(target_info.get("id") or "").strip()
        if not mid:
            raise ValueError("连连商户号为空")
        return False, "", True, mid
    if ch == "both":
        ids = target_info.get("ids") or {}
        abc_mid = str(ids.get("abc") or "").strip()
        ll_mid = str(ids.get("llpay") or "").strip()
        if not abc_mid and not ll_mid:
            raise ValueError("双渠道商户缺少有效商户号")
        return bool(abc_mid), abc_mid, bool(ll_mid), ll_mid
    raise ValueError(f"不支持的商户渠道类型: {ch}")


# ---- 模块二：商户明细导出 ---------------------------------------------------
@app.post("/api/task/detail")
def api_task_detail(req: TaskRequest):
    req.start_date, req.end_date = _validate_task_dates(req.start_date, req.end_date)
    selected = (req.merchant_name or "").strip()
    is_all = ("【全部商户】" in selected) or (not selected)
    if not is_all:
        mapping = load_merchant_mapping()["mapping"]
        target_info = mapping.get(selected)
        if target_info is None:
            raise HTTPException(status_code=400, detail=f"未找到商户「{selected}」，请刷新商户列表后重试")
        try:
            run_abc, abc_filter, run_ll, ll_filter = _resolve_detail_filters(target_info, False)
        except ValueError as ex:
            raise HTTPException(status_code=400, detail=str(ex))
    else:
        run_abc, abc_filter, run_ll, ll_filter = _resolve_detail_filters(None, True)

    def job():
        _task_log("=" * 60)
        _task_log(
            f"开始批量导出商户对账单 | 模式: 农行+连连混合渠道 | "
            f"目标: {selected or '全部商户'} | 周期: {req.start_date} ~ {req.end_date}"
        )
        ok = False
        exported_files = []
        before = _snapshot_output_files(DETAIL_OUTPUT_DIR)
        try:
            split_month = bool(req.split_by_month)
            if run_abc:
                files = core_service.export_abc_order_details(
                    req.start_date, req.end_date, split_by_month=split_month,
                    merchant_filter=abc_filter, log=_task_log, progress_callback=_task_progress,
                )
                exported_files.extend(files or [])

            if run_ll:
                files = core_service.export_llpay_withdraw_details(
                    req.start_date, req.end_date, split_by_month=split_month,
                    merchant_filter=ll_filter, log=_task_log, progress_callback=_task_progress,
                )
                exported_files.extend(files or [])

            if req.merge and exported_files:
                core_service.merge_merchant_channel_excels(exported_files, log=_task_log)

            _task_log("双渠道商户对账单导出完成", "SUCCESS")
            ok = True
        except Exception:
            _log_task_exception("导出对账单出错")
        finally:
            if ok:
                _package_after_task("detail", DETAIL_OUTPUT_DIR, before)
            TASK.finish("商户对账单导出完成" if ok else "导出失败，请查看运行日志", ok)

    started = _start_task("正在导出商户对账单明细...", job)
    if not started:
        raise HTTPException(status_code=409, detail="已有任务正在运行，请等待完成")
    return {"ok": True, "task": "detail"}


# ---- 模块三：财务对账导出 ---------------------------------------------------
@app.post("/api/task/finance")
def api_task_finance(req: TaskRequest):
    req.start_date, req.end_date = _validate_task_dates(req.start_date, req.end_date)
    selected = (req.finance_selection or "").strip()
    selected_name = None
    if selected and "全部" not in selected:
        for m in core_service.FINANCE_FIXED_MERCHANTS:
            mname = m.get("merchant_name", "")
            # 仅接受精确商户名，或前端下拉框完整标签「商户名（渠道）」；禁止单字包含误命中
            if mname and (selected == mname or selected.startswith(mname + "（")):
                selected_name = mname
                break
        if not selected_name:
            raise HTTPException(status_code=400, detail=f"未识别的财务商户选项：{selected}")

    def job():
        _task_log("=" * 60)
        _task_log(
            f"启动财务专属双渠道对账导出 | 目标: {req.finance_selection or '全部商户'} | "
            f"周期: {req.start_date} ~ {req.end_date} | 按月拆分: {req.split_by_month}"
        )
        ok = False
        before = _snapshot_output_files(DETAIL_OUTPUT_DIR)
        try:
            if core_service.export_finance_fixed_merchants(
                start_date=req.start_date,
                end_date=req.end_date,
                split_by_month=bool(req.split_by_month),
                selected_merchant_name=selected_name,
                log=_task_log,
                progress_callback=_task_progress,
            ) is False:
                raise RuntimeError("部分或全部财务对账单导出失败，请查看日志")
            _task_log("财务双渠道账单已导出完毕！", "SUCCESS")
            ok = True
        except Exception:
            _log_task_exception("财务对账导出异常")
        finally:
            if ok:
                _package_after_task("finance", DETAIL_OUTPUT_DIR, before)
            TASK.finish("财务对账导出完成" if ok else "导出失败，请查看运行日志", ok)

    started = _start_task("正在导出财务双渠道账单对账表...", job)
    if not started:
        raise HTTPException(status_code=409, detail="已有任务正在运行，请等待完成")
    return {"ok": True, "task": "finance"}


# ==============================================================================
# 文件浏览与下载
# ==============================================================================
_ZIP_COUNT_CACHE = {}
_ZIP_COUNT_LOCK = threading.Lock()


def _cached_zip_file_count(full_path: str, stat_res) -> Optional[int]:
    """P2-04：按 (path, mtime_ns, size) 缓存 zip 文件数，避免 /api/files 重复解压。"""
    key = (full_path, getattr(stat_res, "st_mtime_ns", int(stat_res.st_mtime)), stat_res.st_size)
    with _ZIP_COUNT_LOCK:
        if key in _ZIP_COUNT_CACHE:
            return _ZIP_COUNT_CACHE[key]
    cnt = None
    try:
        with zipfile.ZipFile(full_path) as zf:
            cnt = len(zf.namelist())
    except Exception:
        cnt = None
    with _ZIP_COUNT_LOCK:
        if len(_ZIP_COUNT_CACHE) > 256:
            _ZIP_COUNT_CACHE.clear()
        _ZIP_COUNT_CACHE[key] = cnt
    return cnt


def _resolve_category_dir(category: str) -> str:
    """P0-04：统一解析文件分类目录，正确支持 merged 子目录。"""
    cat = (category or "").strip().lower()
    if cat == "tax":
        return TAX_OUTPUT_DIR
    if cat in ("detail", "output"):
        return DETAIL_OUTPUT_DIR
    if cat == "merged":
        return os.path.join(DETAIL_OUTPUT_DIR, MERGED_SUBDIR)
    raise HTTPException(status_code=400, detail=f"未知的文件分类: {category}")


def _safe_resolve_file(base_dir: str, rel_path: str) -> str:
    """P0-05：使用 realpath + commonpath 防御同前缀目录绕过与软链逃逸。"""
    if not rel_path or "\x00" in rel_path or os.path.isabs(rel_path):
        raise HTTPException(status_code=400, detail="非法路径")
    base_real = os.path.realpath(base_dir)
    full_real = os.path.realpath(os.path.join(base_real, rel_path))
    try:
        common = os.path.commonpath([base_real, full_real])
    except ValueError:
        raise HTTPException(status_code=400, detail="非法路径")
    if common != base_real or full_real == base_real:
        raise HTTPException(status_code=400, detail="非法路径")
    if not os.path.isfile(full_real):
        raise HTTPException(status_code=404, detail="文件不存在")
    return full_real


def _safe_list_dir(directory, base_label):
    if not os.path.isdir(directory):
        return {"ok": True, "dir": base_label, "exists": False, "files": [], "packages": []}
    files = []
    packages = []
    for root, dirs, filenames in os.walk(directory):
        # 打包目录单独汇总到 packages，不混入普通文件列表
        rel_root = os.path.relpath(root, directory).replace("\\", "/")
        in_package = rel_root.split("/")[0] == PACKAGE_DIRNAME
        for fn in filenames:
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, directory)
            try:
                stat = os.stat(full)
                if in_package:
                    if fn.lower().endswith(".zip"):
                        parts = rel_root.split("/")
                        file_count = _cached_zip_file_count(full, stat)
                        packages.append({
                            "name": fn,
                            "rel_path": rel.replace("\\", "/"),
                            "size": stat.st_size,
                            "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                            "category": base_label,
                            "module": parts[1] if len(parts) > 1 else "",
                            "module_label": PACKAGE_MODULE_LABELS.get(parts[1] if len(parts) > 1 else "", ""),
                            "file_count": file_count,
                        })
                    continue
                files.append({
                    "name": fn,
                    "rel_path": rel.replace("\\", "/"),
                    "size": stat.st_size,
                    "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "category": base_label,
                })
            except OSError:
                pass
    files.sort(key=lambda x: x["mtime"], reverse=True)
    packages.sort(key=lambda x: x["mtime"], reverse=True)
    return {"ok": True, "dir": base_label, "exists": True, "files": files, "packages": packages}


def _ensure_report_category_allowed(request: Request, category: str):
    """按报表类别细粒度校验菜单权限（tax 需 tax；detail/output/merged 需 detail 或 finance；超管放行）。"""
    user = getattr(request.state, "user", None) or {}
    if bool(user.get("is_superadmin")):
        return
    pages = set(user.get("pages") or [])
    cat = (category or "").strip().lower()
    if cat == "tax":
        allowed = "tax" in pages
    elif cat in ("detail", "output", "merged"):
        allowed = bool(pages & {"detail", "finance"})
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="无权访问该类报表文件")


@app.get("/api/files")
def api_files(request: Request, category: str = Query("tax", max_length=32)):
    _ensure_report_category_allowed(request, category)
    base = _resolve_category_dir(category)
    label = "detail" if (category or "").strip().lower() in ("detail", "output") else (category or "").strip().lower()
    return _safe_list_dir(base, label)


@app.get("/api/download")
def api_download(request: Request, category: str = Query("tax", max_length=32), rel_path: str = Query(..., max_length=512)):
    _ensure_report_category_allowed(request, category)
    base = _resolve_category_dir(category)
    full = _safe_resolve_file(base, rel_path)
    filename = os.path.basename(full)
    headers = {"Content-Disposition": _content_disposition(filename)}
    return FileResponse(full, headers=headers)


@app.post("/api/open-dir")
def api_open_dir(request: Request, category: str = Query("tax", max_length=32)):
    _ensure_report_category_allowed(request, category)
    if sys.platform != "win32":
        return {"ok": False, "msg": "当前运行在服务端 Linux 环境，请直接点击文件右侧下载"}
    directory = _resolve_category_dir(category)
    if not os.path.isdir(directory):
        return {"ok": False, "msg": "目标目录尚未生成"}
    try:
        os.startfile(directory)  # Windows 打开资源管理器
        return {"ok": True, "msg": "已打开目录"}
    except Exception:
        logger.exception("open dir failed")
        return {"ok": False, "msg": "打开目录失败"}


# ==============================================================================
# 静态前端托管（构建后的 dist 目录）
# ==============================================================================
# 新目录结构：前端 dist 位于 dashbord-web/frontend/dist
_FRONTEND_DIST = os.path.join(_DASHBOARD_ROOT, "frontend", "dist")
if os.path.isdir(_FRONTEND_DIST):
    from fastapi.staticfiles import StaticFiles  # noqa: E402
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    print(f"报税与对账管理平台 API 启动: http://{args.host}:{args.port}")
    print(f"税表输出目录: {TAX_OUTPUT_DIR}")
    print(f"对账输出目录: {DETAIL_OUTPUT_DIR}")
    try:
        if auth_service.ensure_user_table():
            auth_service.bootstrap_initial_admin()
    except Exception as ex:
        print(f"[WARN] 启动初始化独立用户表失败: {ex}", file=sys.stderr, flush=True)
    # 定时任务：每日 02:00 昨日增量 + 每 30 分钟当日补刷
    # P7：docker-compose 中 web 设 QRZD_RUN_SCHEDULER=0，由独立 qrzd-worker 容器独占调度
    sched = scheduler_mod.start()
    if sched is not None:
        print("APScheduler 已启动: 每日 02:00 昨日增量 / 每 30 分钟当日补刷")
    else:
        print("APScheduler 未在 web 进程内启动（QRZD_RUN_SCHEDULER=0，由独立 worker 负责）")
    uvicorn.run(app, host=args.host, port=args.port)
