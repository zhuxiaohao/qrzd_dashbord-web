# -*- coding: utf-8 -*-
"""token 自动续签接口测试（TestClient，mock qrzd_stats_dashboard_user 查询，不依赖真实数据库）。"""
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

_SALT, _HASH = auth_service.hash_password("StrongPass123", "00112233445566778899aabbccddeeff")


def make_record(**kw):
    rec = {
        "id": 29,
        "username": "xyf",
        "display_name": "测试管理员",
        "password_salt": _SALT,
        "password_hash": _HASH,
        "is_superadmin": 1,
        "status": 1,
        "menu_permissions": json.dumps(auth_service.ALL_MENU_KEYS),
        "remark": "",
    }
    rec.update(kw)
    return rec


class TestAuthRefreshApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        import server
        cls.server = server
        cls.client = TestClient(server.app)

    def setUp(self):
        auth_service.invalidate_user_cache()
        auth_service.clear_revoked_tokens()
        self.addCleanup(auth_service.invalidate_user_cache)
        self.addCleanup(auth_service.clear_revoked_tokens)

    def _login(self):
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record()):
            resp = self.client.post("/api/auth/login", json={"username": "xyf", "password": "StrongPass123"})
        self.assertEqual(resp.status_code, 200)
        return resp.json()["token"]

    def test_refresh_requires_token(self):
        resp = self.client.post("/api/auth/refresh")
        self.assertEqual(resp.status_code, 401)

    def test_refresh_returns_new_token_and_user(self):
        token = self._login()
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record()):
            resp = self.client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["ok"])
        self.assertNotEqual(body["token"], token)
        self.assertEqual(body["expires_in"], auth_service.TOKEN_TTL_SECONDS)
        self.assertEqual(body["user"]["username"], "xyf")
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record()):
            me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
        self.assertEqual(me.status_code, 200)

    def test_refresh_with_expired_token_within_grace(self):
        token = self._login()
        expired_at = auth_service.time.time() + auth_service.TOKEN_TTL_SECONDS + 60
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record()), \
             patch.object(auth_service.time, "time", return_value=expired_at):
            self.assertEqual(
                self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401
            )
            resp = self.client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(resp.status_code, 200)

    def test_sliding_refresh_header_on_near_expiry(self):
        token = self._login()
        near = auth_service.time.time() + auth_service.TOKEN_TTL_SECONDS - 3600
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record()), \
             patch.object(auth_service.time, "time", return_value=near):
            resp = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        fresh = resp.headers.get("X-New-Token")
        self.assertTrue(fresh)
        self.assertNotEqual(fresh, token)
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record()):
            self.assertIsNotNone(auth_service.verify_token(fresh))

    def test_no_refresh_header_when_fresh(self):
        token = self._login()
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record()):
            resp = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.headers.get("X-New-Token"))

    def test_refresh_rejected_for_disabled_account(self):
        token = self._login()
        auth_service.invalidate_user_cache("xyf")
        with patch.object(auth_service, "_fetch_user_row", return_value=make_record(status=0)):
            resp = self.client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 401)


if __name__ == "__main__":
    unittest.main()
