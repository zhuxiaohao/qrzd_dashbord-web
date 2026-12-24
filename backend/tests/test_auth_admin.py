# -*- coding: utf-8 -*-
"""qrzd_admin 登录认证单元测试（不依赖真实数据库，全部 mock 查询层）。"""
import hashlib
import os
import sys
import time
import unittest
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402

DEFAULT_HASH = auth_service.shiro_md5("123456")


def make_record(**kw):
    rec = {
        "id": 29,
        "username": "xyf",
        "password": DEFAULT_HASH,
        "realname": "薛宇峰",
        "remark_name": "11111",
        "admin_type": auth_service.ADMIN_TYPE_WEIXIAO,
        "admin_account_status": auth_service.ADMIN_STATUS_VALID,
        "role_level": 2,
        "status": 0,
    }
    rec.update(kw)
    return rec


class TestQrzdAdminAuth(unittest.TestCase):
    def setUp(self):
        auth_service.clear_user_cache()
        self.addCleanup(auth_service.clear_user_cache)

    def test_shiro_md5_known_vectors(self):
        # 与 Java Shiro 1.9 SimpleHash("MD5", pw, "wx@wx@666@xw", 2) 实测一致
        self.assertEqual(auth_service.shiro_md5("123456"), "f5adae66bdb2d2d68c95445922e6a2d4")
        self.assertEqual(auth_service.shiro_md5("admin123"), "072aa10711f6742fb4325f6212d117ca")
        # 纯手工公式复核
        raw = hashlib.md5(("wx@wx@666@xw" + "123456").encode("utf-8")).digest()
        self.assertEqual(hashlib.md5(raw).hexdigest(), auth_service.shiro_md5("123456"))

    def test_internal_active_login_ok(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, reason = auth_service.authenticate_detail("xyf", "123456")
        self.assertEqual(reason, auth_service.AUTH_OK)
        self.assertEqual(user["username"], "xyf")
        self.assertEqual(user["display"], "薛宇峰")
        self.assertEqual(user["role"], "admin")
        self.assertEqual(user["source"], "qrzd_admin")
        self.assertEqual(user["id"], 29)
        self.assertIn("dashboard", user["pages"])

    def test_wrong_password_and_unknown_user(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            self.assertEqual(auth_service.authenticate_detail("xyf", "bad")[1], auth_service.AUTH_INVALID)
        with patch.object(auth_service, "_fetch_admin_record", return_value=None):
            self.assertEqual(auth_service.authenticate_detail("ghost", "123456")[1], auth_service.AUTH_INVALID)

    def test_disabled_and_org_account_rejected(self):
        disabled = make_record(admin_account_status=auth_service.ADMIN_STATUS_DISABLED)
        with patch.object(auth_service, "_fetch_admin_record", return_value=disabled):
            self.assertEqual(auth_service.authenticate_detail("xyf", "123456")[1], auth_service.AUTH_DISABLED)
        org = make_record(admin_type=1)
        with patch.object(auth_service, "_fetch_admin_record", return_value=org):
            self.assertEqual(auth_service.authenticate_detail("xyf", "123456")[1], auth_service.AUTH_FORBIDDEN)

    def test_db_error_returns_unavailable(self):
        with patch.object(auth_service, "_fetch_admin_record", side_effect=RuntimeError("db down")):
            self.assertEqual(auth_service.authenticate_detail("xyf", "123456")[1], auth_service.AUTH_UNAVAILABLE)

    def test_token_roundtrip_and_tamper(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            verified = auth_service.verify_token(token)
            self.assertIsNotNone(verified)
            self.assertEqual(verified["username"], "xyf")
            tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
            self.assertIsNone(auth_service.verify_token(tampered))

    def test_token_revoked_when_password_changed_or_disabled(self):
        rec = make_record()
        with patch.object(auth_service, "_fetch_admin_record", return_value=rec):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            self.assertIsNotNone(auth_service.verify_token(token))

            # 密码被重置 → 旧 token 失效
            auth_service.clear_user_cache()
            changed = make_record(password=auth_service.shiro_md5("newpass"))
            with patch.object(auth_service, "_fetch_admin_record", return_value=changed):
                self.assertIsNone(auth_service.verify_token(token))

            # 账号被禁用 → 旧 token 失效
            auth_service.clear_user_cache()
            disabled = make_record(admin_account_status=auth_service.ADMIN_STATUS_DISABLED)
            with patch.object(auth_service, "_fetch_admin_record", return_value=disabled):
                self.assertIsNone(auth_service.verify_token(token))

    def test_expired_token_rejected(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            with patch.object(auth_service.time, "time", return_value=time.time() + auth_service.TOKEN_TTL_SECONDS + 10):
                self.assertIsNone(auth_service.verify_token(token))

    def test_role_override_by_env(self):
        with patch.dict(os.environ, {"QRZD_ADMIN_USERS": "", "QRZD_OPS_USERS": "xyf, other"}, clear=False):
            with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
                user, _ = auth_service.authenticate_detail("xyf", "123456")
            self.assertEqual(user["role"], "ops")
        with patch.dict(os.environ, {"QRZD_ADMIN_USERS": "", "QRZD_FINANCE_USERS": "xyf"}, clear=False):
            with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
                user, _ = auth_service.authenticate_detail("xyf", "123456")
            self.assertEqual(user["role"], "finance")
        # BE-03：未命中任何白名单则拒绝登录
        with patch.dict(os.environ, {"QRZD_ADMIN_USERS": "", "QRZD_OPS_USERS": "", "QRZD_FINANCE_USERS": ""}, clear=False):
            with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
                user, reason = auth_service.authenticate_detail("xyf", "123456")
            self.assertIsNone(user)
            self.assertEqual(reason, auth_service.AUTH_FORBIDDEN)

    def test_local_account_fallback_and_disable(self):
        user, reason = auth_service.authenticate_detail("admin", "unit-admin-pass")
        self.assertEqual(reason, auth_service.AUTH_OK)
        self.assertEqual(user["role"], "admin")
        self.assertNotEqual(user.get("source"), "qrzd_admin")

        with patch.object(auth_service, "LOCAL_AUTH_ENABLED", False), \
             patch.object(auth_service, "_fetch_admin_record", return_value=None):
            self.assertEqual(auth_service.authenticate_detail("admin", "admin123")[1], auth_service.AUTH_INVALID)

    def test_same_name_local_miss_falls_back_to_db(self):
        # 本地有 admin 账号，但密码不匹配时，允许命中 qrzd_admin 中同名内部账号
        db_admin = make_record(username="admin", password=auth_service.shiro_md5("DbPass#1"), id=900)
        with patch.object(auth_service, "_fetch_admin_record", return_value=db_admin):
            user, reason = auth_service.authenticate_detail("admin", "DbPass#1")
        self.assertEqual(reason, auth_service.AUTH_OK)
        self.assertEqual(user["source"], "qrzd_admin")

        # 不匹配且数据库侧账号被禁用时，对外仍返回 invalid（不暴露禁用状态）
        disabled = make_record(username="admin", admin_account_status=auth_service.ADMIN_STATUS_DISABLED)
        with patch.object(auth_service, "_fetch_admin_record", return_value=disabled):
            self.assertEqual(auth_service.authenticate_detail("admin", "whatever")[1], auth_service.AUTH_INVALID)

    # ---------------- token 自动续签 ----------------
    def test_refresh_extends_valid_token(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            old_exp = auth_service.token_exp(token)
            new_token, reason = auth_service.refresh_token(token)
        self.assertEqual(reason, auth_service.AUTH_OK)
        self.assertIsNotNone(new_token)
        self.assertNotEqual(new_token, token)
        self.assertGreaterEqual(auth_service.token_exp(new_token), old_exp)
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            verified = auth_service.verify_token(new_token)
        self.assertIsNotNone(verified)
        self.assertEqual(verified["username"], "xyf")

    def test_refresh_within_grace_after_expiry(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            expired_at = time.time() + auth_service.TOKEN_TTL_SECONDS + 60
            with patch.object(auth_service.time, "time", return_value=expired_at):
                # 过期后业务校验拒绝
                self.assertIsNone(auth_service.verify_token(token))
                # 但宽限期内仍可续签
                new_token, reason = auth_service.refresh_token(token)
                self.assertEqual(reason, auth_service.AUTH_OK)
                self.assertIsNotNone(new_token)
                # 新 token 在“当前时间”下校验有效
                self.assertIsNotNone(auth_service.verify_token(new_token))

    def test_refresh_rejected_after_grace_or_tamper(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            # 篡改签名
            tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
            self.assertEqual(auth_service.refresh_token(tampered)[1], auth_service.AUTH_INVALID)
            # 超出宽限期
            too_late = time.time() + auth_service.TOKEN_TTL_SECONDS + auth_service.TOKEN_REFRESH_GRACE_SECONDS + 10
            with patch.object(auth_service.time, "time", return_value=too_late):
                self.assertEqual(auth_service.refresh_token(token)[1], auth_service.AUTH_INVALID)

    def test_refresh_revoked_when_account_disabled_or_password_changed(self):
        rec = make_record()
        with patch.object(auth_service, "_fetch_admin_record", return_value=rec):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
        # 账号被禁用后不能续签
        auth_service.clear_user_cache()
        disabled = make_record(admin_account_status=auth_service.ADMIN_STATUS_DISABLED)
        with patch.object(auth_service, "_fetch_admin_record", return_value=disabled):
            self.assertEqual(auth_service.refresh_token(token)[1], auth_service.AUTH_INVALID)
        # 密码被重置后不能续签
        auth_service.clear_user_cache()
        changed = make_record(password=auth_service.shiro_md5("newpass"))
        with patch.object(auth_service, "_fetch_admin_record", return_value=changed):
            self.assertEqual(auth_service.refresh_token(token)[1], auth_service.AUTH_INVALID)

    def test_maybe_refresh_only_near_expiry(self):
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            # 刚签发（剩余 12h）不续签
            self.assertIsNone(auth_service.maybe_refresh_token(token, 2 * 3600))
            # 剩余 1 小时（低于阈值 2 小时）时续签
            near = time.time() + auth_service.TOKEN_TTL_SECONDS - 3600
            with patch.object(auth_service.time, "time", return_value=near):
                fresh = auth_service.maybe_refresh_token(token, 2 * 3600)
                self.assertIsNotNone(fresh)
                self.assertNotEqual(fresh, token)
            # 已过期但仍在宽限期：按阈值 0 续签
            expired = time.time() + auth_service.TOKEN_TTL_SECONDS + 60
            with patch.object(auth_service.time, "time", return_value=expired):
                self.assertIsNotNone(auth_service.maybe_refresh_token(token, 0))

    def test_refreshed_token_keeps_password_fingerprint(self):
        # 续签得到的新 token 必须保留 pw 指纹：改密后新 token 校验与再次续签均失败
        with patch.object(auth_service, "_fetch_admin_record", return_value=make_record()):
            user, _ = auth_service.authenticate_detail("xyf", "123456")
            token = auth_service.create_token(user)
            fresh, reason = auth_service.refresh_token(token)
            self.assertEqual(reason, auth_service.AUTH_OK)
            payload = auth_service._decode_payload(fresh, verify_exp=False)
            self.assertIn("pw", payload)
            self.assertIsNotNone(auth_service.verify_token(fresh))

        auth_service.clear_user_cache()
        changed = make_record(password=auth_service.shiro_md5("newpass"))
        with patch.object(auth_service, "_fetch_admin_record", return_value=changed):
            self.assertIsNone(auth_service.verify_token(fresh))
            self.assertEqual(auth_service.refresh_token(fresh)[1], auth_service.AUTH_INVALID)
            self.assertIsNone(auth_service.maybe_refresh_token(fresh, 0))


if __name__ == "__main__":
    unittest.main()
