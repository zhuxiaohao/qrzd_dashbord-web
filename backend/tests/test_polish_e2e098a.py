# -*- coding: utf-8 -*-
"""e2e098a 波次 1 加固单测：超管并发加锁、1062 冲突、active_superadmin、JTI fail-closed 与报表 category 权限隔离。"""
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pymysql
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import server  # noqa: E402
import user_service  # noqa: E402


class TestPolishE2e098a(unittest.TestCase):
    def _mock_conn(self, cursor):
        conn = MagicMock()
        ctx = MagicMock()
        ctx.__enter__.return_value = cursor
        ctx.__exit__.return_value = False
        conn.cursor.return_value = ctx
        return conn

    def test_create_user_rejects_invalid_status(self):
        actor = {"username": "admin", "is_superadmin": True, "pages": list(auth_service.ALL_MENU_KEYS)}
        with self.assertRaises(ValueError):
            user_service.create_user(actor, {
                "username": "alice",
                "password": "password123",
                "status": 2,
            })

    def test_create_user_handles_duplicate_key_1062(self):
        actor = {"username": "admin", "is_superadmin": True, "pages": list(auth_service.ALL_MENU_KEYS)}
        cur = MagicMock()
        cur.fetchone.return_value = None
        cur.execute.side_effect = [
            None,
            pymysql.err.IntegrityError(1062, "Duplicate entry 'alice'"),
        ]
        conn = self._mock_conn(cur)
        with patch.object(user_service, "_conn", return_value=conn):
            with self.assertRaisesRegex(ValueError, "已存在"):
                user_service.create_user(actor, {
                    "username": "alice",
                    "password": "password123",
                    "status": 1,
                })

    def test_update_user_uses_for_update_lock_for_last_superadmin(self):
        actor = {"username": "admin", "is_superadmin": True, "pages": list(auth_service.ALL_MENU_KEYS)}
        cur = MagicMock()
        cur.fetchone.return_value = {
            "id": 2,
            "username": "admin2",
            "display_name": "超管2",
            "is_superadmin": 1,
            "status": 1,
            "menu_permissions": "[]",
            "remark": "",
        }
        cur.fetchall.return_value = [{"id": 2}]
        conn = self._mock_conn(cur)
        with patch.object(user_service, "_conn", return_value=conn):
            with self.assertRaisesRegex(ValueError, "最后一个启用态超级管理员"):
                user_service.update_user(actor, 2, {"status": 0})
        sqls = [str(c.args[0]) for c in cur.execute.call_args_list if c.args]
        self.assertTrue(any("FOR UPDATE" in s for s in sqls), f"expected FOR UPDATE in {sqls}")

    def test_delete_user_uses_for_update_lock_for_last_superadmin(self):
        actor = {"username": "admin", "is_superadmin": True, "pages": list(auth_service.ALL_MENU_KEYS)}
        cur = MagicMock()
        cur.fetchone.return_value = {
            "id": 2,
            "username": "admin2",
            "is_superadmin": 1,
            "status": 1,
        }
        cur.fetchall.return_value = [{"id": 2}]
        conn = self._mock_conn(cur)
        with patch.object(user_service, "_conn", return_value=conn):
            with self.assertRaisesRegex(ValueError, "最后一个启用态超级管理员"):
                user_service.delete_user(actor, 2)
        sqls = [str(c.args[0]) for c in cur.execute.call_args_list if c.args]
        self.assertTrue(any("FOR UPDATE" in s for s in sqls), f"expected FOR UPDATE in {sqls}")

    def test_list_users_includes_active_superadmin_summary(self):
        cur = MagicMock()
        cur.fetchone.side_effect = [
            {"total": 3, "active": 2, "disabled": 1, "superadmin": 2, "active_superadmin": 1},
            {"c": 3},
        ]
        cur.fetchall.return_value = []
        conn = self._mock_conn(cur)
        with patch.object(user_service, "_conn", return_value=conn):
            res = user_service.list_users()
        self.assertEqual(res["summary"]["active_superadmin"], 1)

    def test_check_revoked_jti_db_fail_closed_on_error(self):
        with patch.object(auth_service, "_IS_DEV_OR_TEST", False):
            with patch("core_service.DB_CONFIG", {"host": "127.0.0.1"}):
                with patch("core_service.get_db_connection", side_effect=RuntimeError("db down")):
                    self.assertTrue(auth_service._check_revoked_jti_db("jti-fail-closed-test"))

    def test_report_files_category_permission_isolation(self):
        client = TestClient(server.app)
        tax_only_user = auth_service.sanitize_public_user({
            "username": "taxuser",
            "display_name": "税务",
            "is_superadmin": False,
            "role": "ops",
            "pages": ["tax"],
            "pw_fp": "",
        })
        detail_only_user = auth_service.sanitize_public_user({
            "username": "detailuser",
            "display_name": "明细",
            "is_superadmin": False,
            "role": "finance",
            "pages": ["detail"],
            "pw_fp": "",
        })
        tax_token = auth_service.create_token(tax_only_user)
        detail_token = auth_service.create_token(detail_only_user)

        with tempfile.TemporaryDirectory() as tmp:
            tax_dir = os.path.join(tmp, "tax")
            detail_dir = os.path.join(tmp, "detail")
            os.makedirs(tax_dir, exist_ok=True)
            os.makedirs(detail_dir, exist_ok=True)
            with patch.object(server, "TAX_OUTPUT_DIR", tax_dir), \
                 patch.object(server, "DETAIL_OUTPUT_DIR", detail_dir), \
                 patch.object(auth_service, "verify_token_with_exp", side_effect=lambda tok, raise_on_db_error=False: (tax_only_user if tok == tax_token else detail_only_user, int(auth_service.time.time()) + 3600)):
                r1 = client.get("/api/files", params={"category": "tax"}, headers={"Authorization": f"Bearer {tax_token}"})
                self.assertEqual(r1.status_code, 200)
                r2 = client.get("/api/files", params={"category": "detail"}, headers={"Authorization": f"Bearer {tax_token}"})
                self.assertEqual(r2.status_code, 403)
                r3 = client.get("/api/files", params={"category": "tax"}, headers={"Authorization": f"Bearer {detail_token}"})
                self.assertEqual(r3.status_code, 403)
                r4 = client.get("/api/files", params={"category": "merged"}, headers={"Authorization": f"Bearer {detail_token}"})
                self.assertEqual(r4.status_code, 200)
