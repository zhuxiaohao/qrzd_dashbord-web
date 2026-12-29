"""e2c3ead9 第三轮精细打磨回归测试（T01 / T02 / T10）。"""
import io
import os
import sys
import threading
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import audit_service  # noqa: E402
import auth_service  # noqa: E402
import core_service  # noqa: E402
import export_service  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestPolishE2c3ead9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_finance_task_fails_and_skips_package_when_export_returns_false(self):
        captured = {}

        def sync_start(status_text, fn):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            t.join(timeout=5)
            return True

        req = server.TaskRequest(
            start_date="2026-12-01",
            end_date="2026-12-02",
            split_by_month=False,
            finance_selection="【全部商户】",
        )

        server.TASK.reset()
        try:
            with patch.object(server, "_start_task", side_effect=sync_start), \
                 patch.object(server, "_snapshot_output_files", return_value={}), \
                 patch.object(server, "_package_after_task") as mock_pkg, \
                 patch.object(core_service, "export_finance_fixed_merchants", return_value=False):
                resp = server.api_task_finance(req)
                captured["resp"] = resp
                captured["success"] = server.TASK.snapshot()["success"]
                captured["pkg_called"] = mock_pkg.called
        finally:
            server.TASK.reset()

        self.assertEqual(captured["resp"], {"ok": True, "task": "finance"})
        self.assertIs(captured["success"], False)
        self.assertFalse(captured["pkg_called"])

    def test_split_sql_statements_handles_mysql_hash_comment(self):
        sql = (
            "SELECT 1;\n"
            "# hash comment; 'unterminated quote\n"
            "SELECT '#' AS s;\n"
            "SELECT 2 # trailing; comment\n"
            ";"
        )
        stmts = core_service.split_sql_statements(sql)
        self.assertEqual(len(stmts), 3)
        self.assertEqual(stmts[0], "SELECT 1")
        self.assertEqual(stmts[1], "SELECT '#' AS s")
        self.assertIn("SELECT 2", stmts[2])

    def test_audit_page_rejects_bool_status_min(self):
        with self.assertRaises(ValueError):
            audit_service.page(1, 20, status_min=True)
        with self.assertRaises(ValueError):
            audit_service.page(1, 20, status_min=False)

    def test_endpoint_param_constraints_rel_path_province_and_status(self):
        too_long = "a" * 513
        r_dl = self.client.get(f"/api/download?category=tax&rel_path={too_long}", headers=self.headers)
        self.assertEqual(r_dl.status_code, 422)

        for bad_pid in (0, -1):
            r_city = self.client.get(f"/api/analytics/region/cities?province_id={bad_pid}", headers=self.headers)
            self.assertEqual(r_city.status_code, 422, msg=f"province_id={bad_pid}")

        for bad_status in ("2", "invalid", "1" * 17):
            r_u = self.client.get(f"/api/users?status={bad_status}", headers=self.headers)
            self.assertEqual(r_u.status_code, 422, msg=f"status={bad_status}")

    def test_stats_cache_ttl_today_vs_history_and_screen_key_isolation(self):
        today = date.today()
        hist_end = today - timedelta(days=2)
        hist_start = hist_end - timedelta(days=5)
        captured = []

        def fake_cache(key, ttl, fn):
            captured.append((key, ttl))
            return fn()

        with patch.object(stats_service, "_cache", side_effect=fake_cache), \
             patch.object(stats_service, "_province_ranking", return_value=[]), \
             patch.object(stats_service, "_query", return_value=[]), \
             patch.object(stats_service, "_one", return_value={}):
            stats_service.get_region_analytics(start=hist_start.isoformat(), end=hist_end.isoformat())
            stats_service.get_region_analytics(start=hist_start.isoformat(), end=today.isoformat())
            stats_service.get_channel_analytics(start=hist_start.isoformat(), end=today.isoformat())
            stats_service.get_pay_analytics(start=hist_start.isoformat(), end=today.isoformat())
            stats_service.get_school_analytics(start=hist_start.isoformat(), end=today.isoformat())
            stats_service.get_subscription_analytics(start=hist_start.isoformat(), end=today.isoformat())

        by_key = {}
        for k, ttl in captured:
            by_key.setdefault(k, []).append(ttl)

        self.assertIn(stats_service.TTL_HISTORY, by_key[f"province_rank:{hist_start}:{hist_end}"])
        self.assertIn(stats_service.TTL_TODAY, by_key[f"province_rank:{hist_start}:{today}"])
        self.assertIn(stats_service.TTL_TODAY, by_key[f"top_cities:{hist_start}:{today}"])
        self.assertIn(stats_service.TTL_TODAY, by_key[f"channel_compare:{hist_start}:{today}"])
        self.assertIn(stats_service.TTL_TODAY, by_key[f"pay_ana:{hist_start}:{today}"])
        self.assertIn(stats_service.TTL_TODAY, by_key[f"school_ana:{hist_start}:{today}:20"])
        self.assertIn(stats_service.TTL_TODAY, by_key[f"sub_ana:{hist_start}:{today}"])

        screen_keys = []

        def fake_screen_cache(key, ttl, fn):
            screen_keys.append((key, ttl))
            if key == "screen_data":
                return fn()
            return []

        with patch.object(stats_service, "_cache", side_effect=fake_screen_cache), \
             patch.object(stats_service, "get_overview", return_value={}), \
             patch.object(stats_service, "get_trend", return_value=[]), \
             patch.object(stats_service, "get_channel_distribution", return_value=[]), \
             patch.object(stats_service, "get_top_merchants", return_value=[]), \
             patch.object(stats_service, "get_hourly_distribution", return_value=[]), \
             patch.object(stats_service, "_province_ranking", return_value=[]):
            stats_service.get_screen_data()

        self.assertTrue(any(k.startswith("screen_province_rank:") and ttl == stats_service.TTL_SCREEN for k, ttl in screen_keys))
        self.assertFalse(any(k.startswith("province_rank:") for k, _ in screen_keys))

    def test_subscription_timing_sort_handles_none_bucket(self):
        tm_rows = [
            {"bucket": None, "users": 3},
            {"bucket": 2, "users": 5},
            {"bucket": 0, "users": 7},
        ]

        def fake_query(sql, params=()):
            if "qrzd_stats_subscription_timing" in sql:
                return tm_rows
            return []

        with patch.object(stats_service, "_cache", side_effect=lambda k, t, fn: fn()), \
             patch.object(stats_service, "_query", side_effect=fake_query):
            res = stats_service.get_subscription_analytics(days=90)

        self.assertEqual([x["bucket"] for x in res["timing"]], [0, 2, None])

    def test_export_headers_unified_units(self):
        fake_business = {
            "period": {"days": 30, "start": "2026-11-28", "end": "2026-12-27"},
            "summary": {
                "orders": 1, "gmv": 100.0, "users": 1, "avg_order_value": 100.0,
                "orders_per_user": 1.0, "refund_orders": 0, "refund_amount": 0.0,
                "refund_rate": 0.0,
            },
            "compare": {},
            "trend_daily": [{"label": "2026-12-01", "orders": 1, "users": 1, "gmv": 100.0}],
            "monthly_heatmap": [{"y": 2026, "m": 12, "orders": 1, "gmv": 100.0}],
            "quarterly": [{"y": 2026, "q": 4, "orders": 1, "gmv": 100.0}],
            "semester": [{"semester": "2026 秋季", "orders": 1, "gmv": 100.0}],
            "weekday": [{"label": "周一", "orders": 1, "gmv": 100.0}],
        }
        with patch.object(stats_service, "get_business_analytics", return_value=fake_business):
            buf, _ = export_service._build_business(30)
        wb = load_workbook(io.BytesIO(buf))
        self.assertEqual(list(wb["订单趋势"].iter_rows(values_only=True))[0], ("日期", "订单数", "下单用户数", "GMV(元)"))
        self.assertEqual(list(wb["月度热力"].iter_rows(values_only=True))[0], ("年份", "月份", "订单数", "GMV(元)"))
        self.assertEqual(list(wb["季度对比"].iter_rows(values_only=True))[0], ("年份", "季度", "订单数", "GMV(元)"))
        self.assertEqual(list(wb["学期销量"].iter_rows(values_only=True))[0], ("学期", "订单数", "GMV(元)"))
        self.assertEqual(list(wb["周内分布"].iter_rows(values_only=True))[0], ("星期", "订单数", "GMV(元)"))

        fake_school = {
            "period": {"days": 30, "start": "2026-11-28", "end": "2026-12-27"},
            "summary": {
                "schools_with_orders": 1, "total_schools": 10, "coverage_rate": 10.0,
                "orders": 1, "gmv": 100.0, "avg_gmv_per_school": 100.0,
                "refund_orders": 0, "refund_rate": 0.0,
            },
            "schools": [{
                "rank": 1, "school_id": 1, "school_name": "测试学校", "province_name": "浙江",
                "city_name": "杭州", "orders": 1, "gmv": 100.0, "share_gmv": 100.0,
                "refund_orders": 0, "refund_rate": 0.0,
            }],
        }
        with patch.object(stats_service, "get_school_analytics", return_value=fake_school):
            buf_s, _ = export_service._build_school(30)
        wb_s = load_workbook(io.BytesIO(buf_s))
        self.assertEqual(
            list(wb_s["学校排行TOP50"].iter_rows(values_only=True))[0],
            ("排名", "学校ID", "学校", "省", "市", "订单数", "GMV(元)", "GMV占比(%)", "退款订单数", "退款率(%)"),
        )

        fake_silent = {
            "summary": {"total": 0, "warn": 0, "high": 0, "danger": 0, "max_days": 0},
            "rows": [],
        }
        with patch.object(stats_service, "get_silent_merchants_all", return_value=fake_silent):
            buf_sm, _ = export_service._build_silent_merchants(90)
        wb_sm = load_workbook(io.BytesIO(buf_sm))
        self.assertEqual(
            list(wb_sm["沉默商户"].iter_rows(values_only=True))[0],
            ("商户号", "商户名称", "渠道", "最后下单日期", "沉默天数", "风险等级",
             "近90天订单数", "近90天GMV(元)", "累计订单数", "累计GMV(元)"),
        )


if __name__ == "__main__":
    unittest.main()
