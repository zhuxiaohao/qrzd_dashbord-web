# -*- coding: utf-8 -*-
"""token 自动续签接口测试（TestClient，mock qrzd_admin 查询，不依赖真实数据库）。"""
import os
import sys
import unittest
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import auth_service  # noqa: E402

DEFAULT_HASH = auth_service.shiro_md5("test-pass-123")


def make_record(**kw):
    rec = {
        "id": 29,
        "username": "test_admin",
        "password": DEFAULT_HASH,
        "realname": "测试用户",
        "remark_name": "11111",
        "admin_type": auth_service.ADMIN_TYPE_WEIXIAO,
        "admin_account_status": auth_service.ADMIN_STATUS_VALID,
        "role_level": 2,
        "status": 0,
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
        auth_service.clear_user_cache()
        self.addCleanup(auth_service.clear_user_cache)

    def _login(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            resp = self.client.post("/api/auth/login", json={"username": "test_admin", "password": "test-pass-123"})
        self.assertEqual(resp.status_code, 200)
        return resp.json()["token"]

    def test_refresh_requires_token(self):
        resp = self.client.post("/api/auth/refresh")
        self.assertEqual(resp.status_code, 401)

    def test_refresh_returns_new_token_and_user(self):
        token = self._login()
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            resp = self.client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["token"])
        self.assertNotEqual(body["token"], token)
        self.assertEqual(body["expires_in"], auth_service.TOKEN_TTL_SECONDS)
        self.assertEqual(body["user"]["username"], "test_admin")
        # 新 token 可访问受保护接口
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
        self.assertEqual(me.status_code, 200)

    def test_refresh_with_expired_token_within_grace(self):
        token = self._login()
        expired_at = auth_service.time.time() + auth_service.TOKEN_TTL_SECONDS + 60
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()), \
             patch.object(auth_service.time, "time", return_value=expired_at):
            # 业务接口用过期 token 返回 401
            self.assertEqual(
                self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401
            )
            # 续签接口仍可续签（宽限期内）
            resp = self.client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.json()["ok"])

    def test_sliding_refresh_header_on_near_expiry(self):
        token = self._login()
        near = auth_service.time.time() + auth_service.TOKEN_TTL_SECONDS - 3600
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()), \
             patch.object(auth_service.time, "time", return_value=near):
            resp = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        fresh = resp.headers.get("X-New-Token")
        self.assertTrue(fresh)
        self.assertNotEqual(fresh, token)
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            self.assertIsNotNone(auth_service.verify_token(fresh))

    def test_no_refresh_header_when_fresh(self):
        token = self._login()
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            resp = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.headers.get("X-New-Token"))

    def test_refresh_rejected_for_disabled_account(self):
        token = self._login()
        disabled = make_record(admin_account_status=auth_service.ADMIN_STATUS_DISABLED)
        # 清掉登录时写入的状态缓存，模拟 60s 缓存过期后读到禁用状态
        auth_service.clear_user_cache()
        with patch.object(auth_service, "_fetch_admin_record", return_value=disabled):
            resp = self.client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 401)


if __name__ == "__main__":
    unittest.main()
