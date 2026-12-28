# -*- coding: utf-8 -*-
"""独立账密认证单元测试（唯一数据源 qrzd_stats_dashboard_user + PBKDF2-SHA256 + 菜单驱动权限）。"""
import json
import os
import sys
import unittest
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402


def make_user_row(**kw):
    salt, pw_hash = auth_service.hash_password(kw.pop("plain_password", "StrongPass123"), "00112233445566778899aabbccddeeff")
    row = {
        "id": 10,
        "username": "alice",
        "display_name": "爱丽丝",
        "password_salt": salt,
        "password_hash": pw_hash,
        "is_superadmin": 0,
        "status": 1,
        "menu_permissions": json.dumps(["dashboard", "business"]),
        "remark": "测试用户",
    }
    row.update(kw)
    return row


class TestStandaloneAuth(unittest.TestCase):
    def setUp(self):
        auth_service.invalidate_user_cache()
        auth_service.clear_revoked_tokens()
        self.addCleanup(auth_service.invalidate_user_cache)
        self.addCleanup(auth_service.clear_revoked_tokens)

    def test_pbkdf2_hash_and_verify(self):
        salt, pw_hash = auth_service.hash_password("MySecret!99")
        self.assertEqual(len(salt), 32)
        self.assertEqual(len(pw_hash), 64)
        self.assertTrue(auth_service.verify_password("MySecret!99", salt, pw_hash))
        self.assertFalse(auth_service.verify_password("WrongPass!99", salt, pw_hash))

    def test_login_success_and_token_roundtrip(self):
        row = make_user_row()
        with patch.object(auth_service, "_fetch_user_row", return_value=row):
            user, reason = auth_service.authenticate_detail("alice", "StrongPass123")
            self.assertEqual(reason, auth_service.AUTH_OK)
            self.assertEqual(user["username"], "alice")
            self.assertEqual(user["pages"], ["dashboard", "business"])
            tok = auth_service.create_token(user)
            verified = auth_service.verify_token(tok)
            self.assertIsNotNone(verified)
            self.assertEqual(verified["username"], "alice")
            # 篡改签名拒绝
            self.assertIsNone(auth_service.verify_token(tok[:-1] + ("0" if tok[-1] != "0" else "1")))

    def test_wrong_password_and_unknown_user(self):
        row = make_user_row()
        with patch.object(auth_service, "_fetch_user_row", return_value=row):
            u, r = auth_service.authenticate_detail("alice", "wrong")
            self.assertIsNone(u)
            self.assertEqual(r, auth_service.AUTH_INVALID)
        with patch.object(auth_service, "_fetch_user_row", return_value=None):
            u, r = auth_service.authenticate_detail("nobody", "StrongPass123")
            self.assertIsNone(u)
            self.assertEqual(r, auth_service.AUTH_INVALID)

    def test_disabled_user_rejected_on_login_and_token(self):
        row = make_user_row(status=1)
        with patch.object(auth_service, "_fetch_user_row", return_value=row):
            user, _ = auth_service.authenticate_detail("alice", "StrongPass123")
            tok = auth_service.create_token(user)
            self.assertIsNotNone(auth_service.verify_token(tok))

        disabled_row = dict(row, status=0)
        auth_service.invalidate_user_cache("alice")
        with patch.object(auth_service, "_fetch_user_row", return_value=disabled_row):
            u, r = auth_service.authenticate_detail("alice", "StrongPass123")
            self.assertIsNone(u)
            self.assertEqual(r, auth_service.AUTH_DISABLED)
            self.assertIsNone(auth_service.verify_token(tok))

    def test_db_error_returns_unavailable(self):
        with patch.object(auth_service, "_fetch_user_row", side_effect=RuntimeError("db down")):
            u, r = auth_service.authenticate_detail("alice", "StrongPass123")
            self.assertIsNone(u)
            self.assertEqual(r, auth_service.AUTH_UNAVAILABLE)

    def test_password_change_revokes_old_token(self):
        row = make_user_row()
        with patch.object(auth_service, "_fetch_user_row", return_value=row):
            user, _ = auth_service.authenticate_detail("alice", "StrongPass123")
            tok = auth_service.create_token(user)
            self.assertIsNotNone(auth_service.verify_token(tok))
        new_salt, new_hash = auth_service.hash_password("AnotherPass!23")
        new_row = dict(row, password_salt=new_salt, password_hash=new_hash)
        auth_service.invalidate_user_cache("alice")
        with patch.object(auth_service, "_fetch_user_row", return_value=new_row):
            self.assertIsNone(auth_service.verify_token(tok))

    def test_menu_permission_update_applies_immediately(self):
        row = make_user_row(menu_permissions=json.dumps(["dashboard"]))
        with patch.object(auth_service, "_fetch_user_row", return_value=row):
            user, _ = auth_service.authenticate_detail("alice", "StrongPass123")
            tok = auth_service.create_token(user)
            v1 = auth_service.verify_token(tok)
            self.assertEqual(v1["pages"], ["dashboard"])
        updated = dict(row, menu_permissions=json.dumps(["dashboard", "pay"]))
        auth_service.invalidate_user_cache("alice")
        with patch.object(auth_service, "_fetch_user_row", return_value=updated):
            v2 = auth_service.verify_token(tok)
            self.assertEqual(v2["pages"], ["dashboard", "pay"])


if __name__ == "__main__":
    unittest.main()
