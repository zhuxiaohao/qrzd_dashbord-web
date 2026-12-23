# -*- coding: utf-8 -*-
"""公司自研杂志专项统计：归类互斥性与聚合结果测试（订单明细口径）。"""
import os
import sys
import unittest
from datetime import date
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import stats_service  # noqa: E402


class TestOwnMagazines(unittest.TestCase):
    def test_group_classification(self):
        cases = [
            ("漫画国学", "manhua_guoxue"),
            ("漫话国学", "manhua_guoxue"),
            ("喜欢写作文", "xihuan_xiezuowen"),
            ("少年作家·喜欢写作文", "xihuan_xiezuowen"),
            ("幽默大师", "youmo_dashi"),
            ("看图说画", "kantu_shuohua"),
            ("看图说画（注音版）", "kantu_shuohua"),
            ("看图说画+快乐书画与手工", "kantu_shuohua"),
            ("奶龙来了", "nailong_lailai"),
            ("兴趣英语（基础版）", "xingqu_basic"),
            ("兴趣英语（1-3年级）", "xingqu_basic"),
            ("兴趣英语（提升版）", "xingqu_advanced"),
            ("兴趣英语（4-6年级）", "xingqu_advanced"),
            ("兴趣英语", "xingqu_yingyu"),
            ("兴趣英语（高段）", "xingqu_yingyu"),
            ("读者", None),
        ]
        for name, expect in cases:
            key, _label = stats_service._own_magazine_group(name)
            self.assertEqual(key, expect, f"归类错误: {name}")

    def test_analytics_aggregation(self):
        past = (date.today() - date.resolution).isoformat()
        fake_rows = [
            {"stat_date": past, "name": "奶龙来了", "orders": 100, "quantity": 101, "gmv": 1400},
            {"stat_date": past, "name": "兴趣英语（基础版）", "orders": 50, "quantity": 50, "gmv": 700},
            {"stat_date": past, "name": "兴趣英语（提升版）", "orders": 30, "quantity": 30, "gmv": 420},
            {"stat_date": past, "name": "兴趣英语", "orders": 20, "quantity": 20, "gmv": 280},
            {"stat_date": past, "name": "看图说画（注音版）", "orders": 10, "quantity": 10, "gmv": 140},
            {"stat_date": past, "name": "漫话国学", "orders": 5, "quantity": 5, "gmv": 70},
            {"stat_date": past, "name": "读者", "orders": 999, "quantity": 999, "gmv": 9999},
        ]
        with patch.object(stats_service, "_query", return_value=fake_rows), \
             patch.object(stats_service, "_cache", side_effect=lambda k, ttl, fn: fn()):
            res = stats_service.get_own_magazines_analytics(2, past, past)

        self.assertEqual(res["total"]["orders"], 215)
        self.assertEqual(res["total"]["quantity"], 216)
        self.assertEqual(res["total"]["gmv"], 3010)
        self.assertEqual(res["total"]["group_count"], 8)
        self.assertEqual(len(res["trend"]), 1)
        self.assertEqual(res["trend"][0]["quantity"], 216)
        self.assertEqual(res["items"][0]["label"], "奶龙来了")
        self.assertAlmostEqual(round(sum(x["order_share"] for x in res["items"]), 2), 100.0, places=1)
        self.assertEqual(len(res["breakdown"]), 6)
        self.assertEqual([x["label"] for x in res["items"] if x["label"] == "漫画国学"][0], "漫画国学")


if __name__ == "__main__":
    unittest.main()
