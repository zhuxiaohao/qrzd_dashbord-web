# -*- coding: utf-8 -*-
"""用户总用户数与下单次数分布快照单元测试（快照命中、实时回退、7档补齐、Excel 导出）。"""
import io
import os
import sys
import unittest
from datetime import date
from unittest.mock import patch

from openpyxl import load_workbook

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import export_service  # noqa: E402
import stats_service  # noqa: E402


class TestUserOrderFrequency(unittest.TestCase):
    def setUp(self):
        stats_service.clear_cache()

    def tearDown(self):
        stats_service.clear_cache()

    def test_snapshot_hit_skips_live_and_fills_all_7_buckets(self):
        fake_rows = [
            {"sort_order": 1, "bucket": "1次", "users": 70, "orders": 70, "gmv": 7000.0, "total_users": 1000, "updated_at": "2026-12-27 02:00:00"},
            {"sort_order": 2, "bucket": "2次", "users": 30, "orders": 60, "gmv": 5000.0, "total_users": 1000, "updated_at": "2026-12-27 02:00:00"},
        ]
        with patch.object(stats_service, "_query", return_value=fake_rows) as mock_q, \
             patch.object(stats_service, "_user_order_frequency_live") as mock_live:
            res = stats_service.get_user_order_frequency(scope="all")
        mock_q.assert_called_once()
        mock_live.assert_not_called()
        self.assertEqual(res["source"], "snapshot")
        self.assertEqual(res["total_users"], 1000)
        self.assertEqual(res["active_users"], 100)
        self.assertEqual(res["repeat_users"], 30)
        self.assertEqual(res["repeat_rate"], 30.0)
        self.assertEqual(res["total_orders"], 130)
        self.assertEqual(res["total_gmv"], 12000.0)
        self.assertEqual(len(res["buckets"]), 7)
        self.assertEqual(res["buckets"][0]["share_users"], 70.0)
        self.assertEqual(res["buckets"][6]["bucket"], "10次以上")
        self.assertEqual(res["buckets"][6]["users"], 0)

    def test_live_fallback_when_snapshot_empty_uses_receipt(self):
        sqls = []

        def fake_query(sql, params=None):
            sqls.append(sql)
            if stats_service.USER_FREQ_SNAPSHOT_TABLE in sql:
                return []
            return [{"sort_order": 1, "bucket": "1次", "users": 10, "orders": 10, "gmv": 1000.0}]

        with patch.object(stats_service, "_query", side_effect=fake_query), \
             patch.object(stats_service, "_total_users_all", return_value=50):
            res = stats_service.get_user_order_frequency(days=90, start="2026-09-29", end="2026-12-27", scope="period")
        self.assertEqual(res["source"], "live")
        self.assertEqual(res["total_users"], 50)
        self.assertTrue(any("SUM(receipt)" in s for s in sqls))
        self.assertEqual(res["period"]["days"], 90)

    def test_user_analytics_includes_total_users(self):
        with patch.object(stats_service, "_user_period_metrics", return_value={"period_users": 10, "new_users": 4, "old_users": 6, "repeat_users": 2}), \
             patch.object(stats_service, "_summary", return_value={"orders": 12, "gmv": 1200.0, "orders_per_user": 1.2, "avg_order_value": 100.0}), \
             patch.object(stats_service, "_total_users_all", return_value=1626945), \
             patch.object(stats_service, "_query", return_value=[]), \
             patch.object(stats_service, "_retention", return_value=[]), \
             patch.object(stats_service, "_semester_retention", return_value=[]):
            res = stats_service.get_user_analytics(90)
        self.assertEqual(res["summary"]["total_users"], 1626945)

    def test_export_user_includes_total_users_and_frequency_sheet(self):
        fake_user = {
            "summary": {
                "total_users": 1626945,
                "period_users": 100,
                "new_users": 40,
                "old_users": 60,
                "repeat_users": 20,
                "repurchase_rate": 20.0,
                "orders": 130,
                "gmv": 13000.0,
                "orders_per_user": 1.3,
                "avg_order_value": 100.0,
            },
            "compare": {},
            "new_user_trend": [],
            "semester_retention": [],
        }
        fake_freq = {
            "buckets": [
                {"bucket": "1次", "users": 80, "share_users": 80.0, "orders": 80, "share_orders": 61.54, "gmv": 8000.0, "share_gmv": 61.54, "avg_gmv_per_user": 100.0},
            ]
        }
        with patch.object(stats_service, "get_user_analytics", return_value=fake_user), \
             patch.object(stats_service, "get_user_order_frequency", return_value=fake_freq):
            buf, _fname = export_service._build_user(365)
        wb = load_workbook(io.BytesIO(buf))
        self.assertIn("下单次数分布", wb.sheetnames)
        ov_rows = dict((r[0], r[1]) for r in wb["用户概览"].iter_rows(min_row=2, values_only=True))
        self.assertEqual(ov_rows["历史累计总用户数"], 1626945)
        freq_rows = list(wb["下单次数分布"].iter_rows(values_only=True))
        self.assertEqual(freq_rows[1][0], "1次")


if __name__ == "__main__":
    unittest.main()
