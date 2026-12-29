# -*- coding: utf-8 -*-
"""V2 二轮复核修复项单元测试（V2-DATA-01, V2-BE-05, V2-BE-06, V2-DATA-04）。"""
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import channel_adapters  # noqa: E402
import core_service  # noqa: E402
import report_service  # noqa: E402
import scheduler  # noqa: E402


class TestV2Fixes(unittest.TestCase):
    def test_v2_data_01_weekly_report_status_keys(self):
        lock_conn = MagicMock()
        lock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"lk": 1}
        with patch.object(core_service, "get_db_connection", return_value=lock_conn), \
             patch.object(report_service, "generate", return_value={"file": "w.xlsx", "ok": True}), \
             patch.object(scheduler, "_persist_state"):
            scheduler.run_weekly_report()
            st = scheduler.status()
            self.assertIsNotNone(st["last_weekly_report"])
            self.assertTrue(st["last_weekly_report"]["ok"])
            self.assertIsNotNone(st["last_report"])
            self.assertTrue(st["last_report"]["ok"])

    def test_v2_be_05_channel_adapters_formula_sanitized_and_no_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = os.path.join(tmp, "detail.xlsx")
            df = pd.DataFrame([{
                "商户编号": "M1",
                "订单编号": "O1",
                "订单金额": 100.0,
                "退款金额": 0.0,
                "商户金额": 99.0,
                "平台服务费": 1.0,
                "订单时间": "2026-12-01 10:00:00",
                "备注": "=CMD|'/C calc'!A0",
            }])
            ok = channel_adapters.write_detail_excel(out_file, df, "订单时间", split_by_month=False)
            self.assertTrue(ok)
            self.assertTrue(os.path.isfile(out_file))
            self.assertFalse(os.path.exists(out_file + ".part"))
            read_df = pd.read_excel(out_file)
            self.assertTrue(str(read_df.loc[0, "备注"]).startswith("'="))

    def test_v2_be_05_report_service_cleans_part_on_error(self):
        lock_conn = MagicMock()
        lock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"lk": 1}
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(report_service, "_lock_conn", return_value=lock_conn), \
                 patch.object(report_service, "REPORT_DIR", tmp), \
                 patch.object(report_service.stats_service, "get_business_analytics", return_value={
                     "summary": {"orders": 1, "gmv": 1, "users": 1, "avg_order_value": 1, "orders_per_user": 1, "refund_rate": 0},
                     "compare": {},
                     "trend_daily": [],
                 }), \
                 patch.object(report_service.stats_service, "get_pay_analytics", return_value={
                     "summary": {"conv_rate": 100, "orders_unpaid": 0, "gmv_paid": 1, "avg_pay_minutes": 1},
                     "channels": [],
                 }), \
                 patch.object(report_service.stats_service, "get_product_analytics", return_value={"packs": []}), \
                 patch.object(report_service.stats_service, "get_school_analytics", return_value={"schools": []}), \
                 patch.object(report_service.stats_service, "get_subscription_analytics", return_value={
                     "summary": {"renewal_rate": 0, "mature_renewal_rate": 0},
                     "monthly": [],
                     "timing": [],
                 }), \
                 patch("openpyxl.Workbook.save", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    report_service.generate("weekly")
            parts = [f for f in os.listdir(tmp) if f.endswith(".part")]
            self.assertEqual(parts, [])

    def test_v2_be_06_merge_tax_reports_raises_on_save_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_id = os.path.join(tmp, "农行-《平台内的经营者和从业人员身份信息报送表》导入模板.csv")
            with open(src_id, "w", encoding="utf-8") as f:
                f.write("m1\nm2\nm3\n")
                f.write(",".join(core_service.ID_HEADERS) + "\n")
                row = [""] * len(core_service.ID_HEADERS)
                row[0] = "1"
                row[1] = "Y"
                row[2] = "测试商户"
                f.write(",".join(row) + "\n")
            with patch.object(core_service, "save_standard_csv", return_value=False):
                with self.assertRaises(RuntimeError):
                    core_service.merge_tax_reports(tax_output_dir=tmp)

    def test_v2_data_04_single_curdate_in_refresh_sql(self):
        sql_dir = os.path.join(BACKEND_DIR, "sql")
        for fn in ("05_refresh_today.sql", "23_refresh_recent_daily.sql"):
            with open(os.path.join(sql_dir, fn), encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(text.count("CURDATE()"), 1, f"{fn} should call CURDATE() only once")


if __name__ == "__main__":
    unittest.main()
