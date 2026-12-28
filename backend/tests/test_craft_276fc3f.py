# -*- coding: utf-8 -*-
"""276fc3fd 精修回归测试：P0 日期契约归一化、/api/* no-store 安全头与 GZip 压缩。"""
import os
import sys
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestCraft276fc3f(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_validate_task_dates_accepts_date_and_datetime_normalizes(self):
        self.assertEqual(
            server._validate_task_dates("2026-11-01", "2026-11-30"),
            ("2026-11-01", "2026-11-30"),
        )
        self.assertEqual(
            server._validate_task_dates("2026-11-01 00:00:00", "2026-11-30 23:59:59"),
            ("2026-11-01", "2026-11-30"),
        )
        for bad_s, bad_e in (
            ("2026-11-01 25:00:00", "2026-11-30 23:59:59"),
            ("2026-11-01T00:00:00", "2026-11-30"),
            ("2026-11-01garbage", "2026-11-30"),
            ("2026-02-30", "2026-03-01"),
            ("2026-12-01", "2026-11-01"),
        ):
            with self.assertRaises(HTTPException) as ctx:
                server._validate_task_dates(bad_s, bad_e)
            self.assertEqual(ctx.exception.status_code, 400)

    def test_periods_default_value_accepted_by_all_three_task_endpoints(self):
        pr = self.client.get("/api/periods", headers=self.headers)
        self.assertEqual(pr.status_code, 200)
        default_p = next(p for p in pr.json()["periods"] if p.get("default"))
        payload = {"start_date": default_p["start"], "end_date": default_p["end"]}

        with patch.object(server, "_start_task", return_value=True) as mock_start:
            r_tax = self.client.post("/api/task/tax", json={**payload, "mode": "all"}, headers=self.headers)
            r_detail = self.client.post("/api/task/detail", json={**payload, "merchant_name": ""}, headers=self.headers)
            r_finance = self.client.post("/api/task/finance", json={**payload, "finance_selection": ""}, headers=self.headers)

        self.assertEqual(r_tax.status_code, 200, r_tax.text)
        self.assertEqual(r_detail.status_code, 200, r_detail.text)
        self.assertEqual(r_finance.status_code, 200, r_finance.text)
        self.assertEqual(mock_start.call_count, 3)

    def test_api_responses_include_no_store_cache_control(self):
        r = self.client.get("/api/periods", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        self.assertEqual(r.headers.get("pragma"), "no-cache")

    def test_large_json_response_supports_gzip(self):
        fake_rows = [{"school_id": i, "school_name": f"测试学校名称填充文本_{i:04d}", "orders": i, "gmv": i * 10} for i in range(120)]
        with patch.object(stats_service, "get_schools_page", return_value={"rows": fake_rows, "total": len(fake_rows), "page": 1, "page_size": 120}):
            r = self.client.get("/api/analytics/schools?days=90", headers={**self.headers, "Accept-Encoding": "gzip"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("content-encoding"), "gzip")
        self.assertEqual(len(r.json()["data"]["rows"]), 120)


if __name__ == "__main__":
    unittest.main()
