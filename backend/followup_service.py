# -*- coding: utf-8 -*-
"""运营异常名单跟进状态与流转留痕服务。"""
from datetime import datetime
import time

import core_service

ALLOWED_ENTITY_TYPES = ("silent_merchant", "unrenewed_user", "unpaid_order", "school")
ALLOWED_STATUSES = ("pending", "following", "recovered", "churned")
MAX_BATCH_KEYS = 200


def _validate_entity_type(entity_type: str) -> str:
    et = str(entity_type or "").strip()
    if et not in ALLOWED_ENTITY_TYPES:
        raise ValueError(f"不支持的跟进对象类型: {et}")
    return et


def _validate_status(status: str) -> str:
    st = str(status or "").strip()
    if st not in ALLOWED_STATUSES:
        raise ValueError(f"不支持的跟进状态: {st}")
    return st


def _validate_entity_key(entity_key: str) -> str:
    ek = str(entity_key or "").strip()
    if not ek or len(ek) > 128:
        raise ValueError("entity_key 长度必须在 1~128 字符之间")
    return ek


def _fmt_dt(val) -> str:
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    return str(val)


def _row_get(row, key, idx):
    if isinstance(row, dict):
        return row.get(key)
    return row[idx]


def get_followups_map(entity_type: str, entity_keys) -> dict:
    """批量查询当前跟进状态（单条 IN 查询，零 N+1），返回 {entity_key: record}。"""
    et = _validate_entity_type(entity_type)
    seen = set()
    cleaned = []
    for raw in (entity_keys or []):
        k = str(raw or "").strip()
        if not k or len(k) > 128 or k in seen:
            continue
        seen.add(k)
        cleaned.append(k)
    if len(cleaned) > MAX_BATCH_KEYS:
        raise ValueError(f"单次批量查询 keys 不能超过 {MAX_BATCH_KEYS} 个")
    if not cleaned:
        return {}

    placeholders = ",".join(["%s"] * len(cleaned))
    sql = (
        "SELECT entity_key, entity_name, status, assignee, note, updated_by, updated_at "
        f"FROM qrzd_ops_followup WHERE entity_type = %s AND entity_key IN ({placeholders})"
    )
    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, tuple([et] + cleaned))
            rows = cur.fetchall() or []
    finally:
        conn.close()

    out = {}
    for r in rows:
        ek = _row_get(r, "entity_key", 0)
        out[ek] = {
            "entity_type": et,
            "entity_key": ek,
            "entity_name": _row_get(r, "entity_name", 1) or "",
            "status": _row_get(r, "status", 2) or "pending",
            "assignee": _row_get(r, "assignee", 3) or "",
            "note": _row_get(r, "note", 4) or "",
            "updated_by": _row_get(r, "updated_by", 5) or "",
            "updated_at": _fmt_dt(_row_get(r, "updated_at", 6)),
        }
    return out


def upsert_followup(
    entity_type: str,
    entity_key: str,
    entity_name: str = "",
    status: str = "pending",
    assignee: str = "",
    note: str = "",
    operator: str = "",
) -> dict:
    """在同一事务内更新跟进主表并追加状态流转日志。"""
    et = _validate_entity_type(entity_type)
    ek = _validate_entity_key(entity_key)
    to_status = _validate_status(status)
    name_clean = str(entity_name or "").strip()[:191]
    assignee_clean = str(assignee or "").strip()[:64]
    note_clean = str(note or "").strip()[:500]
    op_clean = str(operator or "").strip()[:32]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        for attempt in range(3):
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT status FROM qrzd_ops_followup WHERE entity_type = %s AND entity_key = %s LIMIT 1 FOR UPDATE",
                        (et, ek),
                    )
                    old_row = cur.fetchone()
                    from_status = (_row_get(old_row, "status", 0) or "") if old_row else ""
                    cur.execute(
                        "INSERT INTO qrzd_ops_followup "
                        "(entity_type, entity_key, entity_name, status, assignee, note, updated_by, updated_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                        "ON DUPLICATE KEY UPDATE "
                        "entity_name = VALUES(entity_name), status = VALUES(status), "
                        "assignee = VALUES(assignee), note = VALUES(note), "
                        "updated_by = VALUES(updated_by), updated_at = VALUES(updated_at)",
                        (et, ek, name_clean, to_status, assignee_clean, note_clean, op_clean, now_str),
                    )
                    cur.execute(
                        "INSERT INTO qrzd_ops_followup_log "
                        "(entity_type, entity_key, from_status, to_status, assignee, note, operator, created_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        (et, ek, from_status, to_status, assignee_clean, note_clean, op_clean, now_str),
                    )
                conn.commit()
                break
            except Exception as ex:
                try:
                    conn.rollback()
                except Exception:
                    pass
                errno = ex.args[0] if getattr(ex, "args", None) else None
                if errno == 1213 and attempt < 2:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()

    return {
        "entity_type": et,
        "entity_key": ek,
        "entity_name": name_clean,
        "status": to_status,
        "from_status": from_status,
        "assignee": assignee_clean,
        "note": note_clean,
        "updated_by": op_clean,
        "updated_at": now_str,
    }


def list_followup_history(entity_type: str, entity_key: str, limit: int = 30) -> list:
    """查询指定异常对象的跟进历史流水（按时间倒序）。"""
    et = _validate_entity_type(entity_type)
    ek = _validate_entity_key(entity_key)
    lim = max(1, min(int(limit or 30), 100))

    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, entity_type, entity_key, from_status, to_status, assignee, note, operator, created_at "
                "FROM qrzd_ops_followup_log "
                "WHERE entity_type = %s AND entity_key = %s "
                "ORDER BY created_at DESC, id DESC LIMIT %s",
                (et, ek, lim),
            )
            rows = cur.fetchall() or []
    finally:
        conn.close()

    return [{
        "id": _row_get(r, "id", 0),
        "entity_type": _row_get(r, "entity_type", 1) or et,
        "entity_key": _row_get(r, "entity_key", 2) or ek,
        "from_status": _row_get(r, "from_status", 3) or "",
        "to_status": _row_get(r, "to_status", 4) or "",
        "assignee": _row_get(r, "assignee", 5) or "",
        "note": _row_get(r, "note", 6) or "",
        "operator": _row_get(r, "operator", 7) or "",
        "created_at": _fmt_dt(_row_get(r, "created_at", 8)),
    } for r in rows]
