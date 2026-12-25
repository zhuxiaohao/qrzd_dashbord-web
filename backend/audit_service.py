# -*- coding: utf-8 -*-
"""操作审计日志：导出 / 名单查询 / 目标修改 / 报表生成 等敏感操作留痕。"""
from datetime import datetime

import core_service

# 需要留痕的接口（路径精确匹配）与路径前缀（BE-14：补齐认证与审计查询）
AUDIT_EXACT = {
    "/api/auth/login",
    "/api/auth/refresh",
    "/api/auth/logout",
    "/api/audit/recent",
    "/api/audit/page",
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
    "/api/task/tax",
    "/api/task/detail",
    "/api/task/finance",
}
AUDIT_PREFIXES = ("/api/export/",)


def should_audit(method, path):
    if method == "POST" and path in AUDIT_EXACT:
        return True
    if method == "GET" and (path in AUDIT_EXACT or path.startswith(AUDIT_PREFIXES)):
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


def page(page_num=1, page_size=20, q=""):
    """操作审计日志分页查询（支持按用户/路径/参数筛选）。"""
    import stats_service
    page_num = max(1, int(page_num or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    offset = (page_num - 1) * page_size
    kw = (q or "").strip()
    where_sql = ""
    params = []
    if kw:
        where_sql = "WHERE username LIKE %s OR path LIKE %s OR query LIKE %s"
        like = f"%{kw}%"
        params.extend([like, like, like])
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

