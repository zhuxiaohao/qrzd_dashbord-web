# -*- coding: utf-8 -*-
"""4e8c687a 封版加固回归测试：审计日期严格校验与 400 返回、鉴权 jti 强度与非 ASCII 比较防崩溃。"""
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

import audit_service  # noqa: E402
import auth_service  # noqa: E402
import server  # noqa: E402


class TestAuditDateValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_page_rejects_bad_start_format(self):
        with self.assertRaises(ValueError):
            audit_service.page(1, 20, start="not-a-date")

    def test_page_rejects_bad_end_calendar_date(self):
        with self.assertRaises(ValueError):
            audit_service.page(1, 20, end="2026-13-45")

    def test_page_rejects_trailing_garbage(self):
        with self.assertRaises(ValueError):
            audit_service.page(1, 20, start="2026-01-01garbage")
        with self.assertRaises(ValueError):
            audit_service.page(1, 20, end="2026-01-01 00:00:00")

    def test_page_accepts_strict_dates_and_passes_normalized_params(self):
        captured = {}

        def fake_one(sql, params=()):
            captured["count_params"] = list(params or ())
            return {"c": 0}

        def fake_query(sql, params=()):
            captured["query_params"] = list(params or ())
            return []

        with patch("stats_service._one", side_effect=fake_one), \
                patch("stats_service._query", side_effect=fake_query):
            out = audit_service.page(1, 20, start="2026-01-01", end="2026-01-31")
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["total"], 0)
        self.assertIn("2026-01-01 00:00:00", captured["count_params"])
        self.assertIn("2026-01-31 23:59:59", captured["count_params"])

    def test_api_returns_400_for_invalid_dates(self):
        for params in ({"start": "not-a-date"}, {"end": "2026-13-45"}, {"start": "2026-01-01garbage"}):
            resp = self.client.get("/api/audit/page", params=params, headers=self.headers)
            self.assertEqual(resp.status_code, 400, msg=f"{params} -> {resp.status_code}")
            self.assertNotEqual(resp.status_code, 500)


class TestAuthHardening(unittest.TestCase):
    def test_jti_is_128bit_hex(self):
        user = auth_service.public_user("admin")
        tokens = [auth_service.create_token(user) for _ in range(5)]
        jtis = set()
        for tok in tokens:
            payload = auth_service._decode_payload(tok)
            self.assertIsNotNone(payload)
            jti = str(payload.get("jti") or "")
            self.assertEqual(len(jti), 32)
            self.assertTrue(all(c in "0123456789abcdef" for c in jti))
            jtis.add(jti)
        self.assertEqual(len(jtis), 5)

    def test_non_ascii_signature_returns_none_without_raising(self):
        tok = auth_service.create_token(auth_service.public_user("admin"))
        body = tok.rsplit(".", 1)[0]
        self.assertIsNone(auth_service._decode_payload(body + ".中文签名"))
        self.assertIsNone(auth_service._decode_payload("完全非ASCII"))
        self.assertIsNone(auth_service._decode_payload("body.☃"))

    def test_safe_compare_handles_non_ascii(self):
        self.assertFalse(auth_service._safe_compare("中文", "abc"))
        self.assertFalse(auth_service._safe_compare(None, "abc"))
        self.assertTrue(auth_service._safe_compare("中文", "中文"))


class TestWave2BackendPolish(unittest.TestCase):
    def test_missing_table_error_prefers_errno(self):
        import stats_service
        err = Exception(1146, "Table 'qrzd.x' doesn't exist")
        self.assertTrue(stats_service._is_missing_table_error(err))
        self.assertTrue(stats_service._is_missing_table_error(Exception("Table doesn't exist")))
        # 仅 message 里出现 1146 字样、但 errno 非 1146 的异常不应被误判为缺表
        self.assertFalse(stats_service._is_missing_table_error(Exception("error code 1146 in text")))
        self.assertFalse(stats_service._is_missing_table_error(Exception(1054, "Unknown column")))
        self.assertFalse(stats_service._is_missing_table_error(Exception()))

    def test_own_magazines_data_as_of_today_when_range_covers_today(self):
        from datetime import date, timedelta
        import stats_service
        today = date.today()
        yesterday = today - timedelta(days=1)
        stats_service.clear_cache()
        with patch("stats_service._query", return_value=[]):
            res_today = stats_service.get_own_magazines_analytics(1, today.isoformat(), today.isoformat())
            res_past = stats_service.get_own_magazines_analytics(1, yesterday.isoformat(), yesterday.isoformat())
        self.assertEqual(res_today["data_as_of"], today.isoformat())
        self.assertEqual(res_past["data_as_of"], yesterday.isoformat())


if __name__ == "__main__":
    unittest.main()
