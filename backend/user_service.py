# -*- coding: utf-8 -*-
"""独立用户管理服务（qrzd_stats_dashboard_user CRUD、菜单权限配置、重置密码与自助改密）。"""
import json
import pymysql

import auth_service
import core_service

_USER_COLS = (
    "id, username, display_name, is_superadmin, status, menu_permissions, "
    "remark, last_login_at, created_by, updated_by, created_at, updated_at"
)


class ConflictError(ValueError):
    """资源冲突错误（如账号重复，映射 HTTP 409）。"""


USER_TABLE = auth_service.USER_TABLE


def _conn():
    return core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)


def _format_dt(val) -> str:
    if not val:
        return ""
    return val.strftime("%Y-%m-%d %H:%M:%S") if hasattr(val, "strftime") else str(val)


def _format_user_item(row: dict) -> dict:
    """数据库行 → 对外列表项（严禁包含 password_hash / password_salt）。"""
    is_sa = bool(int(row.get("is_superadmin") or 0))
    pages = list(auth_service.ALL_MENU_KEYS) if is_sa else auth_service.normalize_menu_permissions(row.get("menu_permissions"))
    return {
        "id": int(row["id"]),
        "username": str(row.get("username") or "").strip(),
        "display_name": str(row.get("display_name") or "").strip(),
        "is_superadmin": is_sa,
        "status": int(row.get("status") if row.get("status") is not None else 0),
        "menu_permissions": pages,
        "remark": str(row.get("remark") or "").strip(),
        "last_login_at": _format_dt(row.get("last_login_at")),
        "created_by": str(row.get("created_by") or "").strip(),
        "updated_by": str(row.get("updated_by") or "").strip(),
        "created_at": _format_dt(row.get("created_at")),
        "updated_at": _format_dt(row.get("updated_at")),
    }


def _validate_password(pw: str, label: str = "密码") -> str:
    s = str(pw or "")
    if len(s) < auth_service.MIN_PASSWORD_LEN or len(s) > auth_service.MAX_PASSWORD_LEN:
        raise ValueError(f"{label}长度须在 {auth_service.MIN_PASSWORD_LEN}-{auth_service.MAX_PASSWORD_LEN} 位之间")
    if not (any(ch.isalpha() for ch in s) and any(ch.isdigit() for ch in s)):
        raise ValueError(f"{label}须同时包含字母和数字")
    return s


def _ensure_grant_allowed(actor: dict, target_is_sa: bool, target_pages: list):
    """防提权校验：非超管不能创建/赋予超管，且不能授予超出自身菜单集合的权限。"""
    if bool(actor.get("is_superadmin")):
        return
    if target_is_sa:
        raise PermissionError("仅超级管理员可设置超级管理员身份")
    actor_pages = set(actor.get("pages") or [])
    extra = set(target_pages or []) - actor_pages
    if extra:
        raise PermissionError("不能授予超出自身已拥有范围的菜单权限")


def _active_superadmin_ids_for_update(cur) -> list:
    cur.execute(f"SELECT id FROM {USER_TABLE} WHERE status = 1 AND is_superadmin = 1 FOR UPDATE")
    return [int(r["id"] if isinstance(r, dict) else r[0]) for r in (cur.fetchall() or [])]


def list_users(q: str = "", status=None, page: int = 1, page_size: int = 20) -> dict:
    """分页查询用户列表 + 汇总 KPI + 权威菜单目录与预设。"""
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    offset = (page - 1) * page_size
    clauses = []
    params = []

    kw = str(q or "").strip()
    if kw:
        escaped = kw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        clauses.append("(username LIKE %s ESCAPE '\\\\' OR display_name LIKE %s ESCAPE '\\\\' OR remark LIKE %s ESCAPE '\\\\')")
        params.extend([like, like, like])

    if status is not None and str(status).strip() != "":
        st = int(status)
        if st not in (0, 1):
            raise ValueError("status 仅支持 0 / 1")
        clauses.append("status = %s")
        params.append(st)

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT COUNT(*) AS total, "
                f"SUM(CASE WHEN status = 1 THEN 1 ELSE 0 END) AS active, "
                f"SUM(CASE WHEN status = 0 THEN 1 ELSE 0 END) AS disabled, "
                f"SUM(CASE WHEN is_superadmin = 1 THEN 1 ELSE 0 END) AS superadmin, "
                f"SUM(CASE WHEN is_superadmin = 1 AND status = 1 THEN 1 ELSE 0 END) AS active_superadmin "
                f"FROM {USER_TABLE}"
            )
            srow = cur.fetchone() or {}
            summary = {
                "total": int(srow.get("total") or 0),
                "active": int(srow.get("active") or 0),
                "disabled": int(srow.get("disabled") or 0),
                "superadmin": int(srow.get("superadmin") or 0),
                "active_superadmin": int(srow.get("active_superadmin") or 0),
            }

            cur.execute(f"SELECT COUNT(*) AS c FROM {USER_TABLE} {where_sql}", tuple(params))
            trow = cur.fetchone() or {}
            total = int(trow.get("c") or 0)

            cur.execute(
                f"SELECT {_USER_COLS} FROM {USER_TABLE} {where_sql} "
                f"ORDER BY is_superadmin DESC, id ASC LIMIT %s OFFSET %s",
                tuple(params + [page_size, offset]),
            )
            rows = cur.fetchall() or []
    finally:
        conn.close()

    return {
        "items": [_format_user_item(dict(r)) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": summary,
        "menu_catalog": auth_service.MENU_CATALOG,
        "menu_presets": auth_service.MENU_PRESETS,
    }


def create_user(actor: dict, payload: dict) -> dict:
    """开通新账号（含用户名/密码/菜单白名单/防提权校验）。"""
    username = str(payload.get("username") or "").strip().lower()
    if not auth_service.USERNAME_RE.match(username):
        raise ValueError("账号须为 3-32 位字母、数字、点、下划线或短横线")
    password = _validate_password(payload.get("password"), "初始密码")
    display_name = str(payload.get("display_name") or "").strip()[:64] or username
    remark = str(payload.get("remark") or "").strip()[:255]
    is_sa = bool(payload.get("is_superadmin", False))
    status = int(payload.get("status", 1))
    if status not in (0, 1):
        raise ValueError("status 仅支持 0 / 1")
    pages = list(auth_service.ALL_MENU_KEYS) if is_sa else auth_service.normalize_menu_permissions(payload.get("menu_permissions"))
    _ensure_grant_allowed(actor, is_sa, pages)

    salt, pw_hash = auth_service.hash_password(password)
    actor_name = str(actor.get("username") or "")[:64]

    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT id FROM {USER_TABLE} WHERE username = %s LIMIT 1", (username,))
            if cur.fetchone():
                raise ConflictError(f"账号「{username}」已存在")
            try:
                cur.execute(
                    f"INSERT INTO {USER_TABLE} "
                    f"(username, display_name, password_salt, password_hash, is_superadmin, status, menu_permissions, remark, created_by, updated_by) "
                    f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        username, display_name, salt, pw_hash,
                        1 if is_sa else 0, status, json.dumps(pages, ensure_ascii=False),
                        remark, actor_name, actor_name,
                    ),
                )
            except pymysql.err.IntegrityError as ex:
                if getattr(ex, "args", None) and ex.args[0] == 1062:
                    raise ConflictError(f"账号「{username}」已存在")
                raise
            new_id = cur.lastrowid
            cur.execute(
                f"SELECT id, username, display_name, is_superadmin, status, menu_permissions, "
                f"remark, last_login_at, created_by, updated_by, created_at, updated_at "
                f"FROM {USER_TABLE} WHERE id = %s LIMIT 1",
                (new_id,),
            )
            row = cur.fetchone()
        conn.commit()
    finally:
        conn.close()

    auth_service.invalidate_user_cache(username)
    return _format_user_item(dict(row))


def update_user(actor: dict, user_id: int, payload: dict) -> dict:
    """编辑用户基础信息、启禁用与菜单权限（含防锁死与防越权校验）。"""
    uid = int(user_id)
    actor_name = str(actor.get("username") or "").strip().lower()
    actor_is_sa = bool(actor.get("is_superadmin"))

    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id, username, display_name, is_superadmin, status, menu_permissions, remark "
                f"FROM {USER_TABLE} WHERE id = %s LIMIT 1 FOR UPDATE",
                (uid,),
            )
            target = cur.fetchone()
            if not target:
                raise LookupError("账号不存在")
            target = dict(target)
            t_username = str(target.get("username") or "").strip().lower()
            t_is_sa = bool(int(target.get("is_superadmin") or 0))
            t_status = int(target.get("status") if target.get("status") is not None else 0)

            if t_is_sa and not actor_is_sa:
                raise PermissionError("无权修改超级管理员账号")

            new_username = t_username
            if "username" in payload and payload["username"] is not None:
                cand = str(payload["username"]).strip().lower()
                if not auth_service.USERNAME_RE.match(cand):
                    raise ValueError("账号须为 3-32 位字母、数字、点、下划线或短横线")
                if cand != t_username:
                    if t_username == "admin" and t_is_sa:
                        raise ValueError("不能修改系统内置超级管理员的登录名")
                    cur.execute(
                        f"SELECT id FROM {USER_TABLE} WHERE username = %s AND id <> %s LIMIT 1",
                        (cand, uid),
                    )
                    if cur.fetchone():
                        raise ConflictError(f"账号「{cand}」已存在")
                    new_username = cand

            new_display = target["display_name"]
            if "display_name" in payload and payload["display_name"] is not None:
                new_display = str(payload["display_name"]).strip()[:64] or new_username

            new_remark = target["remark"]
            if "remark" in payload and payload["remark"] is not None:
                new_remark = str(payload["remark"]).strip()[:255]

            new_is_sa = t_is_sa
            if "is_superadmin" in payload and payload["is_superadmin"] is not None:
                new_is_sa = bool(payload["is_superadmin"])

            new_status = t_status
            if "status" in payload and payload["status"] is not None:
                st = int(payload["status"])
                if st not in (0, 1):
                    raise ValueError("status 仅支持 0 / 1")
                new_status = st

            if "menu_permissions" in payload and payload["menu_permissions"] is not None:
                new_pages = list(auth_service.ALL_MENU_KEYS) if new_is_sa else auth_service.normalize_menu_permissions(payload["menu_permissions"])
            else:
                new_pages = list(auth_service.ALL_MENU_KEYS) if new_is_sa else auth_service.normalize_menu_permissions(target.get("menu_permissions"))

            _ensure_grant_allowed(actor, new_is_sa, new_pages)

            # 防锁死校验
            if t_username == actor_name and new_status == 0:
                raise ValueError("不能禁用当前登录账号自身")
            if t_username == actor_name and t_is_sa and not new_is_sa:
                raise ValueError("不能取消当前登录账号的超级管理员身份")
            if t_username == "admin" and t_is_sa and not new_is_sa:
                raise ValueError("不能取消系统内置超级管理员身份")
            if t_is_sa and t_status == 1 and (new_status == 0 or not new_is_sa):
                if len(_active_superadmin_ids_for_update(cur)) <= 1:
                    raise ValueError("不能禁用或降级系统中最后一个启用态超级管理员")

            try:
                cur.execute(
                    f"UPDATE {USER_TABLE} SET username = %s, display_name = %s, is_superadmin = %s, status = %s, "
                    f"menu_permissions = %s, remark = %s, updated_by = %s WHERE id = %s",
                    (
                        new_username, new_display, 1 if new_is_sa else 0, new_status,
                        json.dumps(new_pages, ensure_ascii=False), new_remark, actor_name, uid,
                    ),
                )
            except pymysql.err.IntegrityError as ex:
                if getattr(ex, "args", None) and ex.args[0] == 1062:
                    raise ConflictError(f"账号「{new_username}」已存在")
                raise
            cur.execute(f"SELECT {_USER_COLS} FROM {USER_TABLE} WHERE id = %s LIMIT 1", (uid,))
            updated = cur.fetchone()
        conn.commit()
    finally:
        conn.close()

    auth_service.invalidate_user_cache(t_username)
    if new_username != t_username:
        auth_service.invalidate_user_cache(new_username)
    return _format_user_item(dict(updated))


def reset_password(actor: dict, user_id: int, new_password: str) -> dict:
    """管理员重置指定用户密码（更新盐和哈希，旧 Token 因 pw_fp 不匹配即时失效）。"""
    uid = int(user_id)
    pw = _validate_password(new_password, "新密码")
    actor_name = str(actor.get("username") or "").strip().lower()
    actor_is_sa = bool(actor.get("is_superadmin"))

    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT id, username, is_superadmin FROM {USER_TABLE} WHERE id = %s LIMIT 1 FOR UPDATE", (uid,))
            target = cur.fetchone()
            if not target:
                raise LookupError("账号不存在")
            target = dict(target)
            if bool(int(target.get("is_superadmin") or 0)) and not actor_is_sa:
                raise PermissionError("无权重置超级管理员密码")
            salt, pw_hash = auth_service.hash_password(pw)
            cur.execute(
                f"UPDATE {USER_TABLE} SET password_salt = %s, password_hash = %s, updated_by = %s WHERE id = %s",
                (salt, pw_hash, actor_name, uid),
            )
        conn.commit()
    finally:
        conn.close()

    auth_service.invalidate_user_cache(target["username"])
    return {"username": target["username"], "reset": True}


def delete_user(actor: dict, user_id: int) -> dict:
    """删除指定用户（防锁死：禁删内置 admin、自身、最后一个启用态超管；防越权：非超管禁删超管）。"""
    uid = int(user_id)
    actor_name = str(actor.get("username") or "").strip().lower()
    actor_is_sa = bool(actor.get("is_superadmin"))

    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id, username, is_superadmin, status FROM {USER_TABLE} WHERE id = %s LIMIT 1 FOR UPDATE",
                (uid,),
            )
            target = cur.fetchone()
            if not target:
                raise LookupError("账号不存在")
            target = dict(target)
            t_username = str(target.get("username") or "").strip().lower()
            t_is_sa = bool(int(target.get("is_superadmin") or 0))
            t_status = int(target.get("status") if target.get("status") is not None else 0)

            if t_is_sa and not actor_is_sa:
                raise PermissionError("无权删除超级管理员账号")
            if t_username == "admin" and t_is_sa:
                raise ValueError("不能删除系统内置超级管理员账号")
            if t_username == actor_name:
                raise ValueError("不能删除当前登录账号自身")
            if t_is_sa and t_status == 1 and len(_active_superadmin_ids_for_update(cur)) <= 1:
                raise ValueError("不能删除系统中最后一个启用态超级管理员")

            cur.execute(f"DELETE FROM {USER_TABLE} WHERE id = %s", (uid,))
        conn.commit()
    finally:
        conn.close()

    auth_service.invalidate_user_cache(t_username)
    return {"username": t_username, "deleted": True}


def change_own_password(actor: dict, old_password: str, new_password: str) -> dict:
    """当前登录用户校验旧密码后修改本人密码，返回更新后的完整用户对象（含新 pw_fp）。"""
    username = str(actor.get("username") or "").strip().lower()
    if not username:
        raise ValueError("未登录")
    new_pw = _validate_password(new_password, "新密码")
    if old_password == new_pw:
        raise ValueError("新密码不能与原密码相同")

    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id, username, display_name, password_salt, password_hash, is_superadmin, status, menu_permissions "
                f"FROM {USER_TABLE} WHERE username = %s LIMIT 1 FOR UPDATE",
                (username,),
            )
            row = cur.fetchone()
            if not row:
                raise LookupError("账号不存在")
            row = dict(row)
            if int(row.get("status") if row.get("status") is not None else 0) != 1:
                raise ValueError("账号已禁用，无法修改密码")
            if not auth_service.verify_password(old_password, row["password_salt"], row["password_hash"]):
                raise ValueError("原密码错误")
            salt, pw_hash = auth_service.hash_password(new_pw)
            cur.execute(
                f"UPDATE {USER_TABLE} SET password_salt = %s, password_hash = %s, updated_by = %s WHERE id = %s",
                (salt, pw_hash, username, row["id"]),
            )
            row["password_salt"] = salt
            row["password_hash"] = pw_hash
        conn.commit()
    finally:
        conn.close()

    auth_service.invalidate_user_cache(username)
    return auth_service._row_to_user(row)
