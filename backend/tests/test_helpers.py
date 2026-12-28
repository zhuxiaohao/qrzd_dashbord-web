# -*- coding: utf-8 -*-
"""单元测试夹具：注入测试环境密钥与内存态独立账号表替身（不写入任何生产口令）。"""
import json
import os
import sys

os.environ.setdefault("QRZD_ENV", "test")

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import auth_service  # noqa: E402

_TEST_USER_ROWS = {}
_PATCHED = False


def install_test_local_users():
    """在测试进程内安装内存态 qrzd_stats_dashboard_user 测试替身（仅供 unittest 使用）。"""
    global _PATCHED
    ops_pages = [m["key"] for m in auth_service.MENU_CATALOG if m["key"] not in (*auth_service.REPORT_MENU_KEYS, "users")]
    fin_pages = list(auth_service.REPORT_MENU_KEYS)

    admin_salt, admin_hash = auth_service.hash_password("unit-admin-pass", "00112233445566778899aabbccddeeff")
    ops_salt, ops_hash = auth_service.hash_password("unit-ops-pass", "00112233445566778899aabbccddeeff")
    fin_salt, fin_hash = auth_service.hash_password("unit-finance-pass", "00112233445566778899aabbccddeeff")

    _TEST_USER_ROWS.clear()
    _TEST_USER_ROWS.update({
        "admin": {
            "id": 1,
            "username": "admin",
            "display_name": "管理员",
            "password_salt": admin_salt,
            "password_hash": admin_hash,
            "is_superadmin": 1,
            "status": 1,
            "menu_permissions": json.dumps(auth_service.ALL_MENU_KEYS),
            "remark": "测试超管",
        },
        "ops": {
            "id": 2,
            "username": "ops",
            "display_name": "运营",
            "password_salt": ops_salt,
            "password_hash": ops_hash,
            "is_superadmin": 0,
            "status": 1,
            "menu_permissions": json.dumps(ops_pages),
            "remark": "测试运营",
        },
        "finance": {
            "id": 3,
            "username": "finance",
            "display_name": "财务",
            "password_salt": fin_salt,
            "password_hash": fin_hash,
            "is_superadmin": 0,
            "status": 1,
            "menu_permissions": json.dumps(fin_pages),
            "remark": "测试财务",
        },
    })

    if not _PATCHED:
        def _fake_fetch(username):
            row = _TEST_USER_ROWS.get(str(username or "").strip().lower())
            return dict(row) if row else None

        auth_service._fetch_user_row = _fake_fetch

        def _public_user(username):
            row = _TEST_USER_ROWS[str(username or "").strip().lower()]
            return auth_service._row_to_user(row)

        auth_service.public_user = _public_user
        _PATCHED = True

    auth_service.invalidate_user_cache()
