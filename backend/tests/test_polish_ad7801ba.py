# -*- coding: utf-8 -*-
"""ad7801ba 第二轮深水区打磨回归单元测试（T02 / T03）。"""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pandas as pd
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import channel_adapters  # noqa: E402
import core_service  # noqa: E402
import env_loader  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestPolishAd7801ba(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_dec_sum_ignores_inf_nan_and_bad_strings(self):
        vals = [Decimal("1.25"), float("inf"), float("-inf"), float("nan"), None, "not-a-num", "2.75"]
        self.assertEqual(channel_adapters._dec_sum(vals), Decimal("4.00"))

    def test_write_detail_sheets_total_conserves_raw_df(self):
        # 3 个月各 0.004：月度四舍五入均 0.00，但原始明细合计 0.012 -> 总计应为 0.01
        rows = [
            {"付款时间": "2026-01-05 10:00:00", "订单金额": Decimal("0.004"), "退款金额": Decimal("0.00"), "商户金额": Decimal("0.004"), "平台服务费": Decimal("0.00")},
            {"付款时间": "2026-02-05 10:00:00", "订单金额": Decimal("0.004"), "退款金额": Decimal("0.00"), "商户金额": Decimal("0.004"), "平台服务费": Decimal("0.00")},
            {"付款时间": "2026-03-05 10:00:00", "订单金额": Decimal("0.004"), "退款金额": Decimal("0.00"), "商户金额": Decimal("0.004"), "平台服务费": Decimal("0.00")},
        ]
        df = pd.DataFrame(rows)
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            channel_adapters.write_detail_sheets(writer, df, "付款时间", split_by_month=True, summary_total=True)
        buf.seek(0)
        summary = pd.read_excel(buf, sheet_name="月度汇总")
        total = summary.iloc[-1]
        self.assertEqual(total["月份"], "总计")
        self.assertEqual(total["订单总额"], 0.01)
        self.assertEqual(total["商户金额"], 0.01)

    def test_llpay_extras_failure_returns_false_and_no_partial_file(self):
        fake_merchant = {"merchant_name": "测试商户", "abc_id": "", "llpay_id": "LL001"}
        ll_trade = [{
            "连连商户号": "LL001", "提款单号": "D1", "订单编号": "O1",
            "订单金额": Decimal("100.00"), "退款金额": Decimal("0.00"),
            "商户金额": Decimal("99.00"), "平台服务费": Decimal("1.00"),
            "提款单时间": "2026-01-10 10:00:00", "订单时间": "2026-01-09 10:00:00",
        }]
        cur = MagicMock()
        cur.__enter__.return_value = cur
        cur.execute.side_effect = [None, RuntimeError("refund query failed")]
        cur.fetchall.return_value = ll_trade
        conn = MagicMock()
        conn.cursor.return_value = cur
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(core_service, "FINANCE_FIXED_MERCHANTS", [fake_merchant]), \
             patch.object(core_service, "get_db_connection", return_value=conn):
            ok = core_service.export_finance_fixed_merchants(
                "2026-01-01", "2026-01-31", selected_merchant_name="测试商户",
                output_dir=tmpdir, log=lambda *a, **k: None,
            )
            self.assertFalse(ok)
            leftovers = [f for f in os.listdir(tmpdir) if f.endswith(".xlsx")]
            self.assertEqual(leftovers, [])

    def test_split_sql_statements_handles_inline_comments_and_quotes(self):
        sql = """
        -- 整行注释;
        SELECT 'a;b', 'it''s;ok', 'x\\;y' AS v -- 行内注释; 含分号
        FROM t;
        /* 块注释; 内部分号 */
        SELECT 10--1 AS n;
        """
        stmts = core_service.split_sql_statements(sql)
        self.assertEqual(len(stmts), 2)
        self.assertIn("'a;b'", stmts[0])
        self.assertIn("'it''s;ok'", stmts[0])
        self.assertNotIn("行内注释", stmts[0])
        self.assertIn("10--1", stmts[1])

    def test_env_loader_logs_warning_on_read_error(self):
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tmp_path = tf.name
        try:
            err_buf = io.StringIO()
            with patch("builtins.open", side_effect=PermissionError("denied")), redirect_stderr(err_buf):
                env_loader.load_dotenv_once(env_path=tmp_path)
            self.assertIn("PermissionError", err_buf.getvalue())
            self.assertIn(os.path.basename(tmp_path), err_buf.getvalue())
        finally:
            os.remove(tmp_path)

    def test_school_detail_uses_today_ttl_when_range_includes_today(self):
        recorded_ttls = []
        def fake_cache(key, ttl, fn):
            recorded_ttls.append((key, ttl))
            return {}
        with patch.object(stats_service, "_cache", side_effect=fake_cache):
            today_s = date.today().isoformat()
            past_s = (date.today() - timedelta(days=10)).isoformat()
            stats_service.get_school_detail(1, days=7, start=past_s, end=today_s)
            stats_service.get_school_detail(1, days=7, start=past_s, end=(date.today() - timedelta(days=2)).isoformat())
        self.assertEqual(recorded_ttls[0][1], stats_service.TTL_TODAY)
        self.assertEqual(recorded_ttls[1][1], stats_service.TTL_HISTORY)

    def test_silent_merchants_cache_key_includes_date(self):
        keys = []
        def fake_cache(key, ttl, fn):
            keys.append(key)
            return []
        with patch.object(stats_service, "_cache", side_effect=fake_cache):
            stats_service.get_silent_merchants(min_days=30)
        self.assertTrue(keys and date.today().isoformat() in keys[0], msg=f"keys={keys}")

    def test_get_alerts_handles_all_decimal_rows(self):
        one_seq = [
            {"t": Decimal("100"), "p": Decimal("80")},
            {"t": Decimal("200"), "p": Decimal("190")},
            {"o": Decimal("100"), "ro": Decimal("10")},
            {"o": Decimal("200"), "ro": Decimal("2")},
        ]
        mrows = [{"expire_month": "2025-01", "ex": Decimal("2000"), "rn": Decimal("200")}]
        tg = {"is_current": True, "time_progress": 50.0, "gmv": {"has_target": True, "completion": 20.0, "actual": Decimal("100"), "target": Decimal("500"), "projected": Decimal("200")}}
        with patch.object(stats_service, "_one", side_effect=one_seq), \
             patch.object(stats_service, "_query", side_effect=[[], [], [], mrows]), \
             patch.object(stats_service, "get_target_progress", return_value=tg), \
             patch.object(stats_service, "_sub_mature", return_value=True):
            stats_service.clear_cache()
            res = stats_service.get_alerts()
        self.assertTrue(len(res["alerts"]) >= 4)

    def test_unrenewed_school_name_fallback_when_school_id_none(self):
        row = {
            "uid": 1001, "school_id": None, "school_name": None,
            "province_name": "浙江", "city_name": "杭州", "grade_name": "一年级",
            "expire_end": date(2025, 6, 30), "mobile": "13800138000",
        }
        stats_service.clear_cache()
        try:
            with patch.object(stats_service, "_query", return_value=[row]):
                r1 = stats_service.get_unrenewed_accounts("2025-06", limit=10)
                r2 = stats_service.get_unrenewed_accounts_page("2025-06", page=1, page_size=10)
            self.assertEqual(r1["rows"][0]["school_name"], "未知学校")
            self.assertEqual(r2["rows"][0]["school_name"], "未知学校")
        finally:
            stats_service.clear_cache()

    def test_rfm_empty_result_ttl_zero(self):
        captured = {}
        def fake_cache(key, ttl, fn):
            captured["ttl_fn"] = ttl
            return {}
        with patch.object(stats_service, "_cache", side_effect=fake_cache):
            stats_service.get_rfm_analysis(365)
        self.assertTrue(callable(captured["ttl_fn"]))
        self.assertEqual(captured["ttl_fn"]({"users": 0}), 0)
        self.assertEqual(captured["ttl_fn"]({"users": 10}), stats_service.TTL_HEAVY)

    def test_get_forecast_clamps_small_base_and_labels_both_factors(self):
        today = date.today()
        y = today.year
        # 构造连续 18 个完整月：去年基数极大触发钳制 / 去年极小触发回退
        def _ym(offset):
            d = (today.replace(day=1) - timedelta(days=1))
            yy, mm = d.year, d.month
            for _ in range(offset):
                mm -= 1
                if mm == 0:
                    mm = 12
                    yy -= 1
            return f"{yy:04d}-{mm:02d}"

        hist_rows = []
        # 极小基数：last3 每月 100 单 / 10000 元，去年同期仅 1 单 / 10 元 -> factor 回退 1.0
        for i in range(18):
            m = _ym(i)
            if i < 3:
                hist_rows.append({"m": m, "orders": 100, "gmv": Decimal("10000")})
            else:
                hist_rows.append({"m": m, "orders": 1, "gmv": Decimal("10")})
        hist_rows.reverse()
        stats_service.clear_cache()
        try:
            with patch.object(stats_service, "_query", return_value=hist_rows):
                res = stats_service.get_forecast(months=2)
            self.assertIn("订单 1.00 / GMV 1.00", res["forecast"][0]["basis"])
        finally:
            stats_service.clear_cache()

    def test_region_rank_rejects_non_positive_province_id(self):
        for bad in (0, -1):
            resp = self.client.get(f"/api/analytics/region/rank?level=city&province_id={bad}", headers=self.headers)
            self.assertEqual(resp.status_code, 422, msg=f"province_id={bad}")


if __name__ == "__main__":
    unittest.main()
