# -*- coding: utf-8 -*-
"""商品分析首屏性能优化单元测试（快照命中、聚合去重、宽表降级、字段契约）。"""
import os
import sys
import unittest
from datetime import date
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import stats_service  # noqa: E402


class TestProductAnalyticsPerf(unittest.TestCase):
    def setUp(self):
        stats_service.clear_cache()

    def tearDown(self):
        stats_service.clear_cache()

    def test_snapshot_hit_skips_live_computation(self):
        fake_snap = {
            "period": {"days": 90, "start": "2026-09-27", "end": "2026-12-25"},
            "packs": [{"item_pack_id": 1, "title": "测试套餐", "orders": 10, "gmv": 100.0}],
            "magazines": [{"name": "杂志A", "orders": 10, "quantity": 20, "gmv": 200.0}],
            "publishers": [{"press": "出版社A", "orders": 10, "quantity": 20, "gmv": 200.0}],
            "grades": [{"grade_name": "三年级", "orders": 10, "users": 8, "gmv": 100.0}],
            "refund_top": [{"name": "杂志A", "refund_orders": 1, "refund_amount": 10.0}],
            "updated_at": "2026-12-25 11:00:00",
        }
        with patch.object(stats_service, "_product_snapshot_read", return_value=fake_snap) as mock_snap, \
             patch.object(stats_service, "_compute_product_analytics_live") as mock_live:
            res = stats_service.get_product_analytics(90, 10)
        mock_snap.assert_called_once()
        mock_live.assert_not_called()
        self.assertEqual(res["packs"][0]["title"], "测试套餐")

    def test_item_sales_agg_called_once_and_contract_preserved(self):
        sample_sales = [
            {"name": "刊物A", "press": "社1", "orders": 3, "quantity": 10, "gmv": 150.0},
            {"name": "刊物B", "press": "社1", "orders": 2, "quantity": 30, "gmv": 90.0},
            {"name": "刊物C", "press": "社2", "orders": 1, "quantity": 5, "gmv": 300.0},
        ]
        start, end = date(2026, 9, 1), date(2026, 11, 30)
        with patch.object(stats_service, "_pack_ranking", return_value=[]), \
             patch.object(stats_service, "_item_sales_agg", return_value=sample_sales) as mock_sales, \
             patch.object(stats_service, "_grade_agg", return_value=[{"grade_name": "一年级", "orders": 6, "users": 5, "gmv": 540.0}]), \
             patch.object(stats_service, "_item_refund_agg", return_value=[{"name": "刊物A", "refund_orders": 1, "refund_amount": 15.0}]):
            res = stats_service._compute_product_analytics_live(start, end, 91, 10)

        self.assertEqual(mock_sales.call_count, 1)
        self.assertEqual(
            set(res.keys()),
            {"period", "packs", "magazines", "publishers", "total_publishers", "grades", "refund_top", "updated_at"},
        )
        self.assertEqual(res["total_publishers"], 2)
        self.assertEqual(res["magazines"][0]["name"], "刊物B")
        self.assertEqual(res["publishers"][0]["press"], "社1")
        self.assertAlmostEqual(
            sum(x["gmv"] for x in res["magazines"]),
            sum(x["gmv"] for x in res["publishers"]),
            places=2,
        )
        self.assertEqual(set(res["grades"][0].keys()), {"grade_name", "orders", "users", "gmv"})

    def test_item_refund_agg_fallback_when_daily_table_missing(self):
        calls = []

        def fake_query(sql, args=None):
            calls.append(sql)
            if "qrzd_stats_item_refund_daily" in sql:
                raise RuntimeError("Table 'qrzd.qrzd_stats_item_refund_daily' doesn't exist")
            return [
                {"name": "商品低", "refund_orders": 1, "refund_amount": 12.5},
                {"name": "商品高", "refund_orders": 2, "refund_amount": 88.0},
            ]

        with patch.object(stats_service, "_query", side_effect=fake_query):
            res = stats_service._item_refund_agg(date(2026, 10, 1), date(2026, 12, 1))

        self.assertEqual([r["name"] for r in res], ["商品高", "商品低"])
        self.assertEqual(res[0]["refund_amount"], 88.0)
        self.assertTrue(any("qrzd_trade_refund_detail" in s for s in calls))

    def test_grade_agg_fallback_when_daily_table_missing(self):
        def fake_query(sql, args=None):
            if "qrzd_stats_grade_daily" in sql:
                raise RuntimeError("Table 'qrzd.qrzd_stats_grade_daily' doesn't exist")
            return [{"grade_name": "二年级", "orders": 15, "users": 12, "gmv": 1200.5}]

        with patch.object(stats_service, "_query", side_effect=fake_query):
            res = stats_service._grade_agg(date(2026, 10, 1), date(2026, 12, 1), exact_users=False)

        self.assertEqual(res, [{"grade_name": "二年级", "orders": 15, "users": 12, "gmv": 1200.5}])

    def test_item_sales_agg_avoids_qrzd_item_derived_join(self):
        sqls = []
        today = date.today()

        def fake_query(sql, args=None):
            sqls.append(sql)
            if "qrzd_stats_item_sales_daily" in sql:
                return [{"name": "刊物X", "press": "社X", "orders": 2, "quantity": 4, "gmv": 80.0}]
            return [{"name": "刊物X", "orders": 1, "quantity": 2, "gmv": 40.0}]

        with patch.object(stats_service, "_item_press_map", return_value={"刊物X": "社X"}), \
             patch.object(stats_service, "_query", side_effect=fake_query):
            res = stats_service._item_sales_agg(today, today)

        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["press"], "社X")
        self.assertEqual(res[0]["quantity"], 2.0)
        self.assertFalse(any("qrzd_item" in s for s in sqls))


if __name__ == "__main__":
    unittest.main()
