# -*- coding: utf-8 -*-
"""单元测试夹具：注入测试环境密钥与内存态本地测试账号（不写入任何生产口令）。"""
import os
import sys

os.environ.setdefault("QRZD_ENV", "test")
os.environ.setdefault("QRZD_LOCAL_AUTH", "1")
os.environ.setdefault("QRZD_ADMIN_USERS", "xyf,admin")

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import auth_service  # noqa: E402


def install_test_local_users():
    """在测试进程内安装合成测试账号（仅供 unittest 使用）。"""
    salt = "unit-test-salt-01"
    auth_service._USERS.update({
        "admin": {
            "username": "admin",
            "display": "管理员",
            "role": "admin",
            "salt": salt,
            "hash": auth_service._hash_password("unit-admin-pass", salt),
        },
        "ops": {
            "username": "ops",
            "display": "运营",
            "role": "ops",
            "salt": salt,
            "hash": auth_service._hash_password("unit-ops-pass", salt),
        },
        "finance": {
            "username": "finance",
            "display": "财务",
            "role": "finance",
            "salt": salt,
            "hash": auth_service._hash_password("unit-finance-pass", salt),
        },
    })
    auth_service.LOCAL_AUTH_ENABLED = True
