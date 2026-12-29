# -*- coding: utf-8 -*-
"""b07fca83 全栈深度审计修复回归测试（Wave 1-2 & Wave 5 后端关键契约）。"""
import io
import os
import sys
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from openpyxl import load_workbook

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

from fastapi import HTTPException  # noqa: E402
import audit_service  # noqa: E402
import export_service  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestB07fca83Fixes(unittest.TestCase):
    def setUp(self):
        stats_service.clear_cache()

    def tearDown(self):
        stats_service.clear_cache()

    def test_build_product_no_keyerror_and_limit_500(self):
        fake = {
            "period": {"days": 90, "start": "2026-09-27", "end": "2026-12-25"},
            "packs": [{"item_pack_id": 11, "title": "测试套餐", "orders": 5, "gmv": 500.0}],
            "magazines": [{"name": "刊物A", "orders": 3, "quantity": 12, "gmv": 240.0}],
            "publishers": [{"press": "出版社A", "orders": 3, "quantity": 12, "gmv": 240.0}],
            "total_publishers": 1,
            "grades": [{"grade_name": "三年级", "orders": 5, "users": 4, "gmv": 500.0}],
            "refund_top": [{"name": "刊物A", "refund_orders": 1, "refund_amount": 20.0}],
        }
        with patch.object(stats_service, "get_product_analytics", return_value=fake) as mock_fn:
            buf, fname = export_service._build_product(90, "2026-09-27", "2026-12-25")
        mock_fn.assert_called_once_with(90, limit=500, start="2026-09-27", end="2026-12-25", max_limit=500)
        self.assertTrue(fname.endswith(".xlsx"))
        wb = load_workbook(io.BytesIO(buf))
        self.assertEqual(wb.sheetnames, ["套餐排行", "杂志排行", "出版社排行", "年级分布", "退款商品TOP"])
        mag_rows = list(wb["杂志排行"].iter_rows(values_only=True))
        self.assertEqual(mag_rows[0], ("排名", "杂志名称", "出版社", "销量(册)", "订单数", "GMV(元)"))
        self.assertEqual(mag_rows[1][1], "刊物A")
        ref_rows = list(wb["退款商品TOP"].iter_rows(values_only=True))
        self.assertEqual(ref_rows[0], ("排名", "商品名称", "退款订单数", "退款金额(元)"))
        self.assertEqual(ref_rows[1][1], "刊物A")

    def test_build_silent_merchants_exceeds_200_and_forwards_filters(self):
        rows = [
            {
                "merchant_no": f"M{i:04d}",
                "name": f"商户{i}",
                "channel_label": "农行",
                "last_order_date": "2026-09-01",
                "silent_days": 95,
                "level_label": "高风险",
                "orders90": 0,
                "gmv90": 0,
                "orders_all": 10,
                "gmv_all": 1000,
            }
            for i in range(250)
        ]
        fake = {
            "summary": {"total": 250, "warn": 0, "high": 0, "danger": 250, "max_days": 95},
            "rows": rows,
        }
        with patch.object(stats_service, "get_silent_merchants_all", return_value=fake) as mock_fn:
            buf, _fname = export_service.build_export(
                "silent_merchants", days=90, q="测试", channel="abc", level="danger", min_days=90
            )
        mock_fn.assert_called_once_with(q="测试", channel="abc", level="danger", min_days=90)
        wb = load_workbook(io.BytesIO(buf))
        ws = wb["沉默商户"]
        self.assertEqual(ws.max_row - 1, 250)
        sum_rows = dict(list(wb["汇总"].iter_rows(min_row=2, values_only=True)))
        self.assertEqual(sum_rows["沉默商户总数"], 250)

    def test_audit_page_filters_method_and_status(self):
        captured = []

        def fake_one(sql, params=()):
            captured.append((sql, params))
            return {"c": 1}

        def fake_query(sql, params=()):
            captured.append((sql, params))
            return []

        with patch.object(stats_service, "_one", side_effect=fake_one), \
             patch.object(stats_service, "_query", side_effect=fake_query):
            audit_service.page(1, 20, q="tax", method="WRITE", status_min=400, start="2026-12-01", end="2026-12-26")

        self.assertEqual(len(captured), 2)
        count_sql, count_params = captured[0]
        self.assertIn("method NOT IN ('GET', 'HEAD', 'OPTIONS')", count_sql)
        self.assertIn("status_code >= %s", count_sql)
        self.assertIn(400, count_params)
        self.assertIn("2026-12-01 00:00:00", count_params)
        self.assertIn("2026-12-26 23:59:59", count_params)

    def test_product_analytics_max_limit_and_press_field(self):
        sample_sales = [
            {"name": f"刊物{i}", "press": f"出版社{i}", "orders": 2, "quantity": 100 - i, "gmv": 50.0}
            for i in range(60)
        ]
        with patch.object(stats_service, "_pack_ranking", return_value=[]), \
             patch.object(stats_service, "_item_sales_agg", return_value=sample_sales), \
             patch.object(stats_service, "_grade_agg", return_value=[]), \
             patch.object(stats_service, "_item_refund_agg", return_value=[]):
            default_res = stats_service.get_product_analytics(90, limit=500, start="2026-09-01", end="2026-11-30")
            export_res = stats_service.get_product_analytics(90, limit=500, start="2026-09-01", end="2026-11-30", max_limit=500)
        self.assertEqual(len(default_res["magazines"]), 50)
        self.assertEqual(len(export_res["magazines"]), 60)
        self.assertEqual(export_res["magazines"][0]["press"], "出版社0")

    def test_user_freq_midnight_stale_fallback(self):
        yesterday = date.today() - timedelta(days=1)
        y_start = yesterday - timedelta(days=89)
        y_key = stats_service._user_freq_scope_key("period", y_start, yesterday)
        calls = []

        def fake_query(sql, params=()):
            calls.append(params[0] if params else "")
            if params and params[0] == y_key:
                return [{"sort_order": 1, "bucket": "1次", "users": 20, "orders": 20, "gmv": 2000.0, "total_users": 100, "updated_at": "2026-12-26 02:00:00"}]
            return []

        with patch.object(stats_service, "_query", side_effect=fake_query), \
             patch.object(stats_service, "_user_order_frequency_live", side_effect=AssertionError("零点回退不应扫全表")):
            res = stats_service.get_user_order_frequency(days=90, scope="period")
        self.assertEqual(res["source"], "snapshot")
        self.assertTrue(res.get("stale"))
        self.assertEqual(len(calls), 2)

    def test_sanitize_tab_prefix_and_audit_status_min(self):
        import core_service
        self.assertEqual(core_service.sanitize_spreadsheet_cell("\tcmd"), "'\tcmd")
        self.assertEqual(core_service.sanitize_spreadsheet_cell("\r=1+1"), "'\r=1+1")
        with self.assertRaises(ValueError):
            audit_service.page(1, 20, status_min="bad")

    def test_finance_task_rejects_unmatched_merchant(self):
        req = server.TaskRequest(
            start_date="2026-11-01 00:00:00",
            end_date="2026-11-30 23:59:59",
            finance_selection="不存在的测试商户XYZ",
        )
        with self.assertRaises(HTTPException) as ctx:
            server.api_task_finance(req)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_own_magazines_future_range_skips_today_live(self):
        future_start = (date.today() + timedelta(days=5)).isoformat()
        future_end = (date.today() + timedelta(days=10)).isoformat()
        sqls = []

        def fake_query(sql, params=None):
            sqls.append(sql)
            return []

        with patch.object(stats_service, "_query", side_effect=fake_query), \
             patch.object(stats_service, "_today_raw", side_effect=AssertionError("未来区间不应查询今日实时表")):
            res = stats_service.get_own_magazines_analytics(start=future_start, end=future_end)
        self.assertIn("period", res)
        self.assertIn("range", res)
        self.assertEqual(res["period"]["start"], future_start)


if __name__ == "__main__":
    unittest.main()
