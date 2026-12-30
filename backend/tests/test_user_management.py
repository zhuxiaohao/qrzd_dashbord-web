# -*- coding: utf-8 -*-
"""独立用户管理与菜单权限矩阵回归测试。"""
import json
import os
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import server  # noqa: E402
import user_service  # noqa: E402


class TestUserManagement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def setUp(self):
        test_helpers.install_test_local_users()
        self.admin_tok = auth_service.create_token(auth_service.public_user("admin"))
        self.admin_h = {"Authorization": f"Bearer {self.admin_tok}"}

    def test_menu_catalog_and_api_allowed_matrix(self):
        self.assertEqual(len(auth_service.MENU_CATALOG), 20)
        self.assertIn("users", auth_service.ALL_MENU_KEYS)
        self.assertIn("reconciliation", auth_service.ALL_MENU_KEYS)
        fin_preset = next(p["pages"] for p in auth_service.MENU_PRESETS if p["key"] == "finance")
        self.assertIn("reconciliation", fin_preset)
        rec_u = {"is_superadmin": False, "pages": ["reconciliation"]}
        self.assertTrue(auth_service.api_allowed(rec_u, "GET", "/api/reconciliation/overview"))
        self.assertTrue(auth_service.api_allowed(rec_u, "GET", "/api/reconciliation/withdrawals"))
        self.assertTrue(auth_service.api_allowed(rec_u, "GET", "/api/reconciliation/groups/101"))
        self.assertTrue(auth_service.api_allowed(rec_u, "GET", "/api/reconciliation/periods"))
        self.assertTrue(auth_service.api_allowed(rec_u, "GET", "/api/export/reconciliation"))
        self.assertTrue(auth_service.api_allowed(rec_u, "GET", "/api/export/reconciliation-withdrawals"))
        self.assertTrue(auth_service.api_allowed(rec_u, "GET", "/api/export/reconciliation-periods"))
        self.assertFalse(auth_service.api_allowed(rec_u, "POST", "/api/reconciliation/withdrawals"))
        self.assertFalse(auth_service.api_allowed({"is_superadmin": False, "pages": ["dashboard"]}, "GET", "/api/reconciliation/overview"))

        # 仅授予 dashboard + business
        u = {"is_superadmin": False, "pages": ["dashboard", "business"]}
        self.assertTrue(auth_service.api_allowed(u, "GET", "/api/auth/me"))
        self.assertTrue(auth_service.api_allowed(u, "POST", "/api/auth/change-password"))
        self.assertTrue(auth_service.api_allowed(u, "GET", "/api/periods"))
        self.assertTrue(auth_service.api_allowed(u, "GET", "/api/stats/overview"))
        self.assertTrue(auth_service.api_allowed(u, "GET", "/api/analytics/business"))
        self.assertTrue(auth_service.api_allowed(u, "GET", "/api/export/business"))
        self.assertFalse(auth_service.api_allowed(u, "GET", "/api/stats/silent-merchants"))
        self.assertFalse(auth_service.api_allowed(u, "GET", "/api/analytics/pay"))
        self.assertFalse(auth_service.api_allowed(u, "GET", "/api/users"))
        self.assertFalse(auth_service.api_allowed(u, "GET", "/api/task/status"))

        # silent_merchants 专属路由与 followups
        sm = {"is_superadmin": False, "pages": ["silent_merchants"]}
        self.assertTrue(auth_service.api_allowed(sm, "GET", "/api/stats/silent-merchants"))
        self.assertTrue(auth_service.api_allowed(sm, "GET", "/api/ops/followups"))
        self.assertFalse(auth_service.api_allowed(sm, "GET", "/api/stats/overview"))

        # targets 覆盖 alerts/forecast
        tg = {"is_superadmin": False, "pages": ["targets"]}
        self.assertTrue(auth_service.api_allowed(tg, "GET", "/api/targets"))
        self.assertTrue(auth_service.api_allowed(tg, "GET", "/api/analytics/alerts"))
        self.assertTrue(auth_service.api_allowed(tg, "GET", "/api/analytics/forecast"))

        # platform 仅读 DQ + reports；scheduler/audit/dq run 仅超管
        pl = {"is_superadmin": False, "pages": ["platform"]}
        self.assertTrue(auth_service.api_allowed(pl, "GET", "/api/dq/latest"))
        self.assertTrue(auth_service.api_allowed(pl, "GET", "/api/reports/list"))
        self.assertFalse(auth_service.api_allowed(pl, "POST", "/api/dq/run"))
        self.assertFalse(auth_service.api_allowed(pl, "GET", "/api/scheduler/status"))
        self.assertFalse(auth_service.api_allowed(pl, "GET", "/api/audit/recent"))

        # 超级管理员全部放行
        sa = {"is_superadmin": True, "pages": []}
        self.assertTrue(auth_service.api_allowed(sa, "POST", "/api/dq/run"))
        self.assertTrue(auth_service.api_allowed(sa, "GET", "/api/scheduler/status"))
        self.assertTrue(auth_service.api_allowed(sa, "GET", "/api/audit/recent"))
        self.assertTrue(auth_service.api_allowed(sa, "GET", "/api/users"))

    def test_non_superadmin_privilege_escalation_blocked(self):
        actor = {"username": "subadmin", "is_superadmin": False, "pages": ["dashboard", "users"]}
        with self.assertRaises(PermissionError):
            user_service._ensure_grant_allowed(actor, True, ["dashboard"])
        with self.assertRaises(PermissionError):
            user_service._ensure_grant_allowed(actor, False, ["dashboard", "finance"])
        # 授予自身子集允许
        user_service._ensure_grant_allowed(actor, False, ["dashboard"])

    def test_anti_lockout_protections(self):
        class FakeCursor:
            def __init__(self, row, sa_count):
                self.row = row
                self.sa_count = sa_count
                self._last = None

            def execute(self, sql, args=None):
                if "is_superadmin = 1 FOR UPDATE" in sql:
                    self._last = [{"id": i + 1} for i in range(self.sa_count)]
                elif "COUNT(*)" in sql:
                    self._last = {"c": self.sa_count}
                elif "SELECT id, username" in sql:
                    self._last = dict(self.row)
                else:
                    self._last = None

            def fetchone(self):
                return self._last

            def fetchall(self):
                return self._last if isinstance(self._last, list) else []

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class FakeConn:
            def __init__(self, row, sa_count):
                self.cur = FakeCursor(row, sa_count)

            def cursor(self):
                return self.cur

            def commit(self):
                pass

            def close(self):
                pass

        admin_row = {
            "id": 1, "username": "admin", "display_name": "超管",
            "is_superadmin": 1, "status": 1, "menu_permissions": "[]", "remark": "",
        }
        actor = {"username": "admin", "is_superadmin": True, "pages": auth_service.ALL_MENU_KEYS}

        # 禁止禁用自己
        with patch.object(user_service, "_conn", return_value=FakeConn(admin_row, 2)):
            with self.assertRaisesRegex(ValueError, "禁用当前登录账号"):
                user_service.update_user(actor, 1, {"status": 0})

        # 禁止取消自己的超管
        with patch.object(user_service, "_conn", return_value=FakeConn(admin_row, 2)):
            with self.assertRaisesRegex(ValueError, "取消当前登录账号的超级管理员"):
                user_service.update_user(actor, 1, {"is_superadmin": False})

        # 禁止禁用最后一个启用态超管（即使操作者是另一个账号）
        other_actor = {"username": "other", "is_superadmin": True, "pages": auth_service.ALL_MENU_KEYS}
        with patch.object(user_service, "_conn", return_value=FakeConn(admin_row, 1)):
            with self.assertRaisesRegex(ValueError, "最后一个启用态超级管理员"):
                user_service.update_user(other_actor, 1, {"status": 0})

        # 禁止修改内置 admin 登录名
        with patch.object(user_service, "_conn", return_value=FakeConn(admin_row, 2)):
            with self.assertRaisesRegex(ValueError, "内置超级管理员的登录名"):
                user_service.update_user(actor, 1, {"username": "newadmin"})

    def test_delete_user_protections_and_success(self):
        class FakeCursor:
            def __init__(self, row, sa_count):
                self.row = row
                self.sa_count = sa_count
                self.deleted = False
                self._last = None

            def execute(self, sql, args=None):
                if "is_superadmin = 1 FOR UPDATE" in sql:
                    self._last = [{"id": i + 1} for i in range(self.sa_count)]
                elif "COUNT(*)" in sql:
                    self._last = {"c": self.sa_count}
                elif sql.startswith("SELECT"):
                    self._last = dict(self.row) if self.row else None
                elif sql.startswith("DELETE"):
                    self.deleted = True

            def fetchone(self):
                return self._last

            def fetchall(self):
                return self._last if isinstance(self._last, list) else []

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class FakeConn:
            def __init__(self, row, sa_count):
                self.cur = FakeCursor(row, sa_count)

            def cursor(self):
                return self.cur

            def commit(self):
                pass

            def close(self):
                pass

        sa_actor = {"username": "admin", "is_superadmin": True, "pages": auth_service.ALL_MENU_KEYS}
        sub_actor = {"username": "sub", "is_superadmin": False, "pages": ["users"]}
        builtin_admin = {"id": 1, "username": "admin", "is_superadmin": 1, "status": 1}
        other_sa = {"id": 2, "username": "boss2", "is_superadmin": 1, "status": 1}
        normal = {"id": 3, "username": "ops_li", "is_superadmin": 0, "status": 1}

        # 禁删内置 admin
        with patch.object(user_service, "_conn", return_value=FakeConn(builtin_admin, 2)):
            with self.assertRaisesRegex(ValueError, "系统内置"):
                user_service.delete_user(other_sa, 1)
        # 禁删自身
        with patch.object(user_service, "_conn", return_value=FakeConn(other_sa, 2)):
            with self.assertRaisesRegex(ValueError, "当前登录账号"):
                user_service.delete_user(other_sa, 2)
        # 非超管禁删超管
        with patch.object(user_service, "_conn", return_value=FakeConn(other_sa, 2)):
            with self.assertRaises(PermissionError):
                user_service.delete_user(sub_actor, 2)
        # 正常删除普通账号并失效缓存
        conn = FakeConn(normal, 1)
        with patch.object(user_service, "_conn", return_value=conn), \
             patch.object(auth_service, "invalidate_user_cache") as mock_inv:
            res = user_service.delete_user(sa_actor, 3)
        self.assertTrue(res["deleted"])
        self.assertEqual(res["username"], "ops_li")
        self.assertTrue(conn.cur.deleted)
        mock_inv.assert_called_once_with("ops_li")

    def test_change_password_endpoint_revokes_old_token_and_issues_new(self):
        old_tok = self.admin_tok
        updated_user = dict(auth_service.public_user("admin"), pw_fp="newfp1234567890ab")
        with patch.object(user_service, "change_own_password", return_value=updated_user):
            resp = self.client.post(
                "/api/auth/change-password",
                json={"old_password": "unit-admin-pass", "new_password": "NewStrongPassword!9"},
                headers={"Authorization": f"Bearer {old_tok}"},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertTrue(body["ok"])
        self.assertNotEqual(body["token"], old_tok)
        self.assertIsNone(auth_service.verify_token(old_tok))

    def test_users_api_forbidden_without_users_menu(self):
        ops_tok = auth_service.create_token(auth_service.public_user("ops"))
        resp = self.client.get("/api/users", headers={"Authorization": f"Bearer {ops_tok}"})
        self.assertEqual(resp.status_code, 403)

    def test_login_disabled_message_has_no_legacy_wording(self):
        row = {
            "id": 9, "username": "dis", "display_name": "禁用",
            "password_salt": "00112233445566778899aabbccddeeff",
            "password_hash": auth_service.hash_password("StrongPass123", "00112233445566778899aabbccddeeff")[1],
            "is_superadmin": 0, "status": 0, "menu_permissions": "[]", "remark": "",
        }
        with patch.object(auth_service, "_fetch_user_row", return_value=row):
            resp = self.client.post("/api/auth/login", json={"username": "dis", "password": "StrongPass123"})
        self.assertEqual(resp.status_code, 403)
        self.assertNotIn("征订系统", resp.text)
        self.assertNotIn("微校网", resp.text)


if __name__ == "__main__":
    unittest.main()
