# -*- coding: utf-8 -*-
"""新增审计修复计划回归单测（BE-01/02/03/05/06/08/11/15/20, DATA-09）。"""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402

test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import core_service  # noqa: E402
import env_loader  # noqa: E402
import report_service  # noqa: E402
import stats_service  # noqa: E402


class TestFixPlanInvariants(unittest.TestCase):
    def setUp(self):
        auth_service.clear_user_cache()
        auth_service.clear_revoked_tokens()
        self.addCleanup(auth_service.clear_user_cache)
        self.addCleanup(auth_service.clear_revoked_tokens)

    def test_be01_prod_requires_strong_token_secret(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("QRZD_")}
        env["QRZD_ENV"] = "prod"
        env["QRZD_TOKEN_SECRET"] = "short"
        env["QRZD_SHIRO_SALT"] = "some-salt"
        r = subprocess.run(
            [sys.executable, "-c", "import auth_service"],
            capture_output=True, text=True, env=env, cwd=BACKEND_DIR,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("QRZD_TOKEN_SECRET", r.stderr + r.stdout)

    def test_be02_prod_requires_shiro_salt(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("QRZD_")}
        env["QRZD_ENV"] = "prod"
        env["QRZD_TOKEN_SECRET"] = "x" * 40
        env["QRZD_SHIRO_SALT"] = ""
        r = subprocess.run(
            [sys.executable, "-c", "import auth_service"],
            capture_output=True, text=True, env=env, cwd=BACKEND_DIR,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("QRZD_SHIRO_SALT", r.stderr + r.stdout)

    def test_be03_rbac_explicit_whitelist(self):
        with patch.dict(os.environ, {"QRZD_ADMIN_USERS": "boss", "QRZD_OPS_USERS": "op1", "QRZD_FINANCE_USERS": "fn1"}):
            self.assertEqual(auth_service._role_for_admin_record("boss"), "admin")
            self.assertEqual(auth_service._role_for_admin_record("op1"), "ops")
            self.assertEqual(auth_service._role_for_admin_record("fn1"), "finance")
            self.assertIsNone(auth_service._role_for_admin_record("random_internal"))

    def test_be05_token_revocation_on_logout_and_refresh(self):
        u = auth_service.public_user("admin")
        tok = auth_service.create_token(u)
        self.assertIsNotNone(auth_service.verify_token(tok))
        new_tok, reason = auth_service.refresh_token(tok)
        self.assertEqual(reason, auth_service.AUTH_OK)
        self.assertIsNone(auth_service.verify_token(tok))
        self.assertIsNotNone(auth_service.verify_token(new_tok))
        auth_service.revoke_token_jti(new_tok)
        self.assertIsNone(auth_service.verify_token(new_tok))

    def test_be06_formula_injection_neutralized(self):
        self.assertEqual(core_service.sanitize_spreadsheet_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(core_service.sanitize_spreadsheet_cell("+1+1"), "'+1+1")
        self.assertEqual(core_service.sanitize_spreadsheet_cell("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(core_service.sanitize_spreadsheet_cell(-123.45), -123.45)
        self.assertEqual(core_service.sanitize_spreadsheet_cell("正常商户"), "正常商户")

    def test_be08_safe_filename_segment_and_report_path(self):
        seg = core_service.safe_filename_segment("../../evil/name")
        self.assertNotIn("..", seg)
        self.assertNotIn("/", seg)
        with self.assertRaises(ValueError):
            report_service.report_path("../../secret.xlsx")

    def test_be11_ip_rate_limit(self):
        ip = "203.0.113.9"
        for i in range(auth_service.LOGIN_IP_FAIL_MAX):
            auth_service.record_login_result(ip, f"user_{i}", False)
        self.assertFalse(auth_service.check_login_rate_limit(ip, "new_user"))

    def test_be20_env_loader_marks_loaded_when_missing(self):
        env_loader._LOADED = False
        with patch.object(env_loader.os.path, "isfile", return_value=False):
            env_loader.load_dotenv_once(None)
        self.assertTrue(env_loader._LOADED)

    def test_data09_inflight_locks_released(self):
        stats_service.clear_cache()
        for i in range(200):
            stats_service._cache(f"leak_test_{i}", 10, lambda v=i: v)
        self.assertEqual(len(stats_service._inflight_locks), 0)


if __name__ == "__main__":
    unittest.main()
