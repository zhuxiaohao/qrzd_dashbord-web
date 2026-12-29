# -*- coding: utf-8 -*-
"""操作审计日志：导出 / 名单查询 / 目标修改 / 报表生成 等敏感操作留痕。"""
import re
from datetime import datetime, date

import core_service

_DATE_PARAM_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_date_param(val, name):
    """严格校验 YYYY-MM-DD（不接受带尾随字符或非法日历日期），返回 date。"""
    s = str(val or "").strip()
    if not _DATE_PARAM_RE.match(s):
        raise ValueError(f"{name} 必须为 YYYY-MM-DD 格式")
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ValueError(f"{name} 不是有效日期：{s}")

# 需要留痕的接口（路径精确匹配）与路径前缀（BE-14：补齐认证与审计查询）
AUDIT_EXACT = {
    "/api/auth/login",
    "/api/auth/refresh",
    "/api/auth/logout",
    "/api/auth/change-password",
    "/api/audit/recent",
    "/api/audit/page",
    "/api/users",
    "/api/task/clear-logs",
    "/api/targets",
    "/api/ops/followups",
    "/api/reports/generate",
    "/api/reports/download",
    "/api/dq/run",
    "/api/analytics/unpaid",
    "/api/analytics/unpaid/page",
    "/api/analytics/unrenewed",
    "/api/analytics/unrenewed/page",
    "/api/download",
    "/api/open-dir",
    "/api/task/tax",
    "/api/task/detail",
    "/api/task/finance",
}


def should_audit(method, path):
    if method in ("POST", "PUT", "PATCH", "DELETE") and (path in AUDIT_EXACT or path.startswith("/api/users")):
        return True
    if method == "GET" and (path in AUDIT_EXACT or path.startswith("/api/export/")):
        return True
    return False


def log(username, role, method, path, query="", status_code=0, ip=""):
    """写一条审计日志（失败不影响主流程）。"""
    try:
        conn = core_service.get_db_connection(core_service.DB_CONFIG)
        try:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO qrzd_audit_log (created_at, username, role, method, path, query, status_code, ip) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    (username or "")[:32],
                    (role or "")[:16],
                    (method or "")[:8],
                    (path or "")[:255],
                    (query or "")[:500],
                    int(status_code or 0),
                    (ip or "")[:64],
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as ex:
        import sys
        print(f"[ERROR] audit_service.log failed: {ex}", file=sys.stderr, flush=True)


def recent(limit=100):
    import stats_service
    limit = max(1, min(int(limit), 500))
    rows = stats_service._query(
        "SELECT id, created_at, username, role, method, path, query, status_code, ip "
        "FROM qrzd_audit_log ORDER BY id DESC LIMIT %s",
        (limit,),
    )
    out = []
    for r in rows:
        out.append({
            "id": r["id"],
            "created_at": r["created_at"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(r["created_at"], "strftime") else str(r["created_at"]),
            "username": r["username"],
            "role": r["role"],
            "method": r["method"],
            "path": r["path"],
            "query": r["query"],
            "status_code": r["status_code"],
            "ip": r["ip"],
        })
    return out


def page(page_num=1, page_size=20, q="", method="", status_min=None, start=None, end=None):
    """操作审计日志分页查询（支持按用户/路径/参数/方法/状态码/日期筛选）。"""
    import stats_service
    page_num = max(1, int(page_num or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    offset = (page_num - 1) * page_size
    clauses = []
    params = []
    kw = (q or "").strip()
    if kw:
        clauses.append("(username LIKE %s ESCAPE '\\\\' OR path LIKE %s ESCAPE '\\\\' OR query LIKE %s ESCAPE '\\\\')")
        escaped = kw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        params.extend([like, like, like])
    m = (method or "").strip().upper()
    if m == "WRITE":
        clauses.append("method NOT IN ('GET', 'HEAD', 'OPTIONS')")
    elif m in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        clauses.append("method = %s")
        params.append(m)
    elif m:
        raise ValueError("不支持的请求方法筛选")
    if status_min is not None and str(status_min).strip() != "":
        if isinstance(status_min, bool):
            raise ValueError("status_min 必须为整数")
        try:
            sm = int(status_min)
        except (TypeError, ValueError):
            raise ValueError("status_min 必须为整数")
        clauses.append("status_code >= %s")
        params.append(sm)
    start_day = _parse_date_param(start, "start") if start else None
    end_day = _parse_date_param(end, "end") if end else None
    if start_day and end_day and start_day > end_day:
        raise ValueError("start 不能晚于 end")
    if start_day:
        clauses.append("created_at >= %s")
        params.append(f"{start_day.isoformat()} 00:00:00")
    if end_day:
        clauses.append("created_at <= %s")
        params.append(f"{end_day.isoformat()} 23:59:59")
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    tot = stats_service._one(f"SELECT COUNT(*) AS c FROM qrzd_audit_log {where_sql}", tuple(params))
    rows = stats_service._query(
        f"SELECT id, created_at, username, role, method, path, query, status_code, ip "
        f"FROM qrzd_audit_log {where_sql} ORDER BY id DESC LIMIT %s OFFSET %s",
        tuple(params + [page_size, offset]),
    )
    out = [{
        "id": r["id"],
        "created_at": r["created_at"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(r["created_at"], "strftime") else str(r["created_at"]),
        "username": r["username"],
        "role": r["role"],
        "method": r["method"],
        "path": r["path"],
        "query": r["query"],
        "status_code": r["status_code"],
        "ip": r["ip"],
    } for r in rows]
    return {"rows": out, "total": stats_service._num(tot.get("c")), "page": page_num, "page_size": page_size}

