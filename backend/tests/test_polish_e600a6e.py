# -*- coding: utf-8 -*-
"""e600a6eb 精修回归单测：自改登录名解包与先签后吊销、连字符导出主题、半开日期与非法筛选值、409 冲突、user_id >= 1。"""
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import audit_service  # noqa: E402
import auth_service  # noqa: E402
import export_service  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402
import user_service  # noqa: E402


class TestPolishE600a6e(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)

    def test_self_rename_unpacks_tuple_and_issues_new_token_before_revoke(self):
        actor = {
            "id": 2,
            "username": "alice",
            "display_name": "Alice",
            "is_superadmin": True,
            "role": "admin",
            "pages": list(auth_service.ALL_MENU_KEYS),
            "pw_fp": "fp1",
        }
        old_tok = auth_service.create_token(actor)
        updated_item = {
            "id": 2,
            "username": "alice2",
            "display_name": "Alice",
            "is_superadmin": True,
            "status": 1,
            "menu_permissions": list(auth_service.ALL_MENU_KEYS),
        }
        new_row = {
            "id": 2,
            "username": "alice2",
            "display_name": "Alice",
            "password_salt": "s",
            "password_hash": "h",
            "is_superadmin": 1,
            "status": 1,
            "menu_permissions": "[]",
        }
        events = []
        with patch.object(auth_service, "verify_token_with_exp", return_value=(actor, int(auth_service.time.time()) + 3600)), \
             patch.object(user_service, "update_user", return_value=updated_item), \
             patch.object(auth_service, "_get_cached_user_row", return_value=(new_row, None)), \
             patch.object(auth_service, "create_token", side_effect=lambda u: (events.append("create"), "new-tok")[1]), \
             patch.object(auth_service, "revoke_token_jti", side_effect=lambda t: events.append("revoke")):
            r = self.client.put(
                "/api/users/2",
                json={"username": "alice2"},
                headers={"Authorization": f"Bearer {old_tok}"},
            )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["token"], "new-tok")
        self.assertEqual(body["user"]["username"], "alice2")
        self.assertEqual(events, ["create", "revoke"])

    def test_create_duplicate_user_returns_409(self):
        admin_tok = auth_service.create_token(auth_service.public_user("admin"))
        with patch.object(user_service, "create_user", side_effect=user_service.ConflictError("账号「dup」已存在")):
            r = self.client.post(
                "/api/users",
                json={"username": "dup", "password": "password123"},
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
        self.assertEqual(r.status_code, 409)

    def test_user_id_must_be_positive(self):
        admin_tok = auth_service.create_token(auth_service.public_user("admin"))
        r = self.client.put(
            "/api/users/0",
            json={"display_name": "x"},
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        self.assertEqual(r.status_code, 422)

    def test_export_hyphen_alias_normalized(self):
        mock_builder = MagicMock(return_value=(b"xlsx-bytes", "own.xlsx"))
        with patch.dict(export_service._BUILDERS, {"own_magazines": mock_builder}):
            data, fname = export_service.build_export("own-magazines", days=30)
        self.assertEqual(data, b"xlsx-bytes")
        self.assertEqual(fname, "own.xlsx")
        mock_builder.assert_called_once()

    def test_validate_date_range_rejects_half_open_and_reversed(self):
        with self.assertRaises(ValueError):
            stats_service.validate_date_range_params(start="2026-01-01", end=None)
        with self.assertRaises(ValueError):
            stats_service.validate_date_range_params(start=None, end="2026-01-02")
        with self.assertRaises(ValueError):
            stats_service.validate_date_range_params(start="2026-01-10", end="2026-01-01")

    def test_audit_page_rejects_reversed_dates(self):
        with self.assertRaises(ValueError):
            audit_service.page(start="2026-01-10", end="2026-01-01")

    def test_merchants_reject_unknown_channel_and_level(self):
        with patch.object(stats_service, "_cache", return_value=[]):
            with self.assertRaises(ValueError):
                stats_service.get_merchants_page(channel="wechat")
            with self.assertRaises(ValueError):
                stats_service.get_silent_merchants(channel="unknown")
            with self.assertRaises(ValueError):
                stats_service.get_silent_merchants(level="critical")
