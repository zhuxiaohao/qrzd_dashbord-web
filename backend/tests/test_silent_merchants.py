# -*- coding: utf-8 -*-
"""沉默商户分级与筛选测试。"""
import os
import sys
import unittest
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import stats_service  # noqa: E402


class TestSilentMerchants(unittest.TestCase):
    def test_level(self):
        cases = [(0, ""), (29, ""), (30, "warn"), (59, "warn"), (60, "high"),
                 (89, "high"), (90, "danger"), (500, "danger")]
        for days, expect in cases:
            lv, _label = stats_service._silent_level(days)
            self.assertEqual(lv, expect, f"{days}天分级错误")

    def test_filter_and_summary(self):
        from datetime import date, timedelta
        today = date.today()
        rows = [
            {"merchant_no": "m1", "name": "商户A", "last_date": today - timedelta(days=35),
             "orders90": 10, "gmv90": 100, "orders_all": 100, "gmv_all": 1000},
            {"merchant_no": "m2", "name": "商户B", "last_date": today - timedelta(days=95),
             "orders90": 0, "gmv90": 0, "orders_all": 50, "gmv_all": 500},
            {"merchant_no": "m3", "name": "商户C", "last_date": today - timedelta(days=10),
             "orders90": 20, "gmv90": 200, "orders_all": 200, "gmv_all": 2000},
        ]
        with patch.object(stats_service, "_query", return_value=rows), \
             patch.object(stats_service, "_cache", side_effect=lambda k, ttl, fn: fn()), \
             patch.object(stats_service, "merchant_channel", return_value="abc"):
            res = stats_service.get_silent_merchants(page=1, page_size=20, min_days=30)
        self.assertEqual(res["total"], 2)
        self.assertEqual(res["summary"]["warn"], 1)
        self.assertEqual(res["summary"]["danger"], 1)
        self.assertEqual(res["summary"]["max_days"], 95)
        self.assertEqual(res["rows"][0]["merchant_no"], "m2")

        with patch.object(stats_service, "_query", return_value=rows), \
             patch.object(stats_service, "_cache", side_effect=lambda k, ttl, fn: fn()), \
             patch.object(stats_service, "merchant_channel", return_value="abc"):
            res2 = stats_service.get_silent_merchants(page=1, page_size=20, q="商户A", min_days=30)
        self.assertEqual(res2["total"], 1)
        self.assertEqual(res2["rows"][0]["merchant_no"], "m1")


if __name__ == "__main__":
    unittest.main()
