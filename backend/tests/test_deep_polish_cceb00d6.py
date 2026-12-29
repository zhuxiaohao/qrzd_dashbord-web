# -*- coding: utf-8 -*-
"""cceb00d6 深度打磨回归测试：目标值/月份/日期严格校验、DQ 空行防御与各边界加固。"""
import os
import sys
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import dq  # noqa: E402
import report_service  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestWave1TargetValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_target_request_rejects_nan_inf_bool_and_overflow(self):
        bad_values = [
            {"orders": "NaN"},
            {"gmv": "NaN"},
            {"orders": "inf"},
            {"gmv": "-inf"},
            {"orders": True},
            {"gmv": False},
            {"orders": 1e20},
            {"gmv": 1e308},
            {"orders": -1},
            {"gmv": -0.01},
        ]
        for payload in bad_values:
            with self.assertRaises(ValidationError, msg=f"{payload} should be rejected"):
                server.TargetRequest(month="2026-01", **payload)
            # 通过 HTTP 层验证：返回 400/422 而不是 500，且不触达写库
            with patch.object(stats_service, "_conn") as mock_conn:
                body = {"month": "2026-01", **payload}
                resp = self.client.post("/api/targets", json=body, headers=self.headers)
            self.assertIn(resp.status_code, (400, 422), msg=f"{payload} -> {resp.status_code}")
            self.assertFalse(mock_conn.called, msg=f"{payload} 不应触达数据库连接")

    def test_target_request_accepts_valid_values(self):
        req = server.TargetRequest(month="2026-01", orders=10 ** 9, gmv=10 ** 12)
        self.assertEqual(req.orders, 10 ** 9)
        self.assertEqual(req.gmv, 10 ** 12)
        req_none = server.TargetRequest(month="2026-01", orders=None, gmv=100.5)
        self.assertIsNone(req_none.orders)
        self.assertEqual(req_none.gmv, 100.5)
        with self.assertRaises(ValueError):
            server.TargetRequest(month="2026-01", orders=None, gmv=0)
        with self.assertRaises(ValueError):
            server.TargetRequest(month="2026-01", orders=1.5, gmv=None)

    def test_save_target_double_checks_values(self):
        bad_calls = [
            {"orders": "NaN"},
            {"gmv": float("inf")},
            {"orders": True},
            {"orders": 10 ** 9 + 1},
            {"gmv": 10 ** 12 + 1},
            {"orders": -5},
        ]
        for kw in bad_calls:
            with self.assertRaises(ValueError, msg=f"{kw} should be rejected"):
                stats_service.save_target("2026-01", **kw)
            with patch.object(stats_service, "_conn") as mock_conn:
                with self.assertRaises(ValueError):
                    stats_service.save_target("2026-01", **kw)
                self.assertFalse(mock_conn.called)

    def test_save_target_rejects_overflow_http(self):
        with patch.object(stats_service, "_conn") as mock_conn:
            resp = self.client.post(
                "/api/targets", json={"month": "2026-01", "orders": 1e20, "gmv": 1e308}, headers=self.headers
            )
        self.assertIn(resp.status_code, (400, 422))
        self.assertFalse(mock_conn.called)


class TestWave1MonthStrict(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_parse_month_param_strict(self):
        self.assertEqual(stats_service._parse_month_param("2026-01"), "2026-01")
        self.assertEqual(stats_service._parse_month_param("2025-12"), "2025-12")
        for bad in ("2026-01garbage", "2026-13", "2026-00", "2026-1", "202601", "0000-01", "2026-01-01", ""):
            with self.assertRaises(ValueError, msg=f"{bad!r} should be rejected"):
                stats_service._parse_month_param(bad)

    def test_month_truncation_paths_reject_garbage(self):
        with self.assertRaises(ValueError):
            stats_service.save_target("2026-01garbage", orders=10, gmv=100)
        with self.assertRaises(ValueError):
            stats_service.get_unrenewed_accounts("2026-01garbage")
        with self.assertRaises(ValueError):
            stats_service.get_unrenewed_accounts_page("2026-01garbage")
        with self.assertRaises(ValueError):
            stats_service.get_target_progress("2026-01garbage")

    def test_month_http_returns_400(self):
        for path in (
            "/api/analytics/unrenewed?month=2026-01garbage",
            "/api/analytics/unrenewed/page?month=2026-01garbage",
            "/api/targets?month=2026-01garbage",
        ):
            resp = self.client.get(path, headers=self.headers)
            self.assertEqual(resp.status_code, 400, msg=f"{path} -> {resp.status_code}")
        with patch.object(stats_service, "_conn") as mock_conn:
            resp = self.client.post(
                "/api/targets",
                json={"month": "2026-01garbage", "orders": 10, "gmv": 100},
                headers=self.headers,
            )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(mock_conn.called)


class TestWave1DqStrict(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_dq_day_strict_validation(self):
        for bad in ("2026-01-01garbage", "2026-02-30", "2026-1-1", "not-a-date", "2026-01-01 00:00:00"):
            with self.assertRaises(ValueError, msg=f"{bad!r} should be rejected"):
                dq.run_checks(bad)
        # 合法 date 与 date 对象均可通过（不触达真实库）
        with patch.object(dq, "_lock_conn") as mock_lock, patch.object(dq, "_conn") as mock_conn:
            lcur = mock_lock.return_value.cursor.return_value.__enter__.return_value
            lcur.fetchone.return_value = {"lk": 1}
            cur = mock_conn.return_value.cursor.return_value
            cur.fetchall.return_value = []
            self.assertEqual(dq.run_checks("2026-12-20")["check_date"], "2026-12-20")
            self.assertEqual(dq.run_checks(date(2026, 12, 20))["check_date"], "2026-12-20")

    def test_dq_empty_aggregate_rows_no_index_error(self):
        with patch.object(dq, "_lock_conn") as mock_lock, patch.object(dq, "_conn") as mock_conn:
            lcur = mock_lock.return_value.cursor.return_value.__enter__.return_value
            lcur.fetchone.return_value = {"lk": 1}
            mock_conn.return_value.cursor.return_value.fetchall.return_value = []
            res = dq.run_checks("2026-12-20")
        self.assertEqual(res["checked"], 7)
        for c in res["checks"]:
            self.assertEqual(c["wide_value"], 0)
            self.assertEqual(c["live_value"], 0)
            self.assertEqual(c["diff_value"], 0)
            self.assertTrue(c["ok"])
        self.assertTrue(mock_conn.return_value.cursor.called)

    def test_dq_http_invalid_day_returns_400(self):
        for day in ("2026-01-01garbage", "2026-02-30"):
            resp = self.client.post(f"/api/dq/run?day={day}", headers=self.headers)
            self.assertEqual(resp.status_code, 400, msg=f"{day} -> {resp.status_code}")


class TestWave2TaskDates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_task_routes_reject_invalid_dates_without_starting(self):
        bad_ranges = [
            {"start_date": "2026-02-30", "end_date": "2026-03-01"},
            {"start_date": "not-a-date", "end_date": "2026-03-01"},
            {"start_date": "2026-01-01garbage", "end_date": "2026-01-31"},
            {"start_date": "2026-03-01", "end_date": "2026-02-01"},
            {"start_date": "", "end_date": "2026-02-01"},
        ]
        for path in ("/api/task/tax", "/api/task/detail", "/api/task/finance"):
            for rng in bad_ranges:
                with patch.object(server, "_start_task", return_value=True) as mock_start:
                    resp = self.client.post(path, json=rng, headers=self.headers)
                self.assertEqual(resp.status_code, 400, msg=f"{path} {rng} -> {resp.status_code} {resp.text[:160]}")
                self.assertFalse(mock_start.called, msg=f"{path} {rng} 不应启动任务线程")

    def test_task_routes_accept_valid_dates(self):
        good = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
        for path in ("/api/task/tax", "/api/task/detail", "/api/task/finance"):
            with patch.object(server, "_start_task", return_value=True) as mock_start:
                resp = self.client.post(path, json=good, headers=self.headers)
            self.assertEqual(resp.status_code, 200, msg=f"{path} -> {resp.status_code} {resp.text[:200]}")
            self.assertTrue(mock_start.called)


class TestWave2AnalyticsStrictRange(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_analytics_routes_return_400_for_invalid_dates(self):
        paths = [
            "/api/analytics/business",
            "/api/analytics/product",
            "/api/analytics/own-magazines",
            "/api/analytics/user",
            "/api/analytics/user/frequency",
            "/api/analytics/region",
            "/api/analytics/region/cities?province_id=1",
            "/api/analytics/channel",
            "/api/analytics/subscription",
            "/api/analytics/pay",
            "/api/analytics/unpaid",
            "/api/analytics/school",
            "/api/analytics/schools",
            "/api/analytics/product/rank?dim=pack",
            "/api/analytics/region/rank?level=province",
            "/api/analytics/subscription/schools",
            "/api/analytics/unpaid/page",
            "/api/analytics/school/detail?school_id=1",
        ]
        for path in paths:
            sep = "&" if "?" in path else "?"
            url = path + sep + "start=2026-01-01garbage&end=2026-01-31"
            with patch.object(stats_service, "_conn", side_effect=AssertionError("参数非法时不应触达数据库")):
                resp = self.client.get(url, headers=self.headers)
            self.assertEqual(resp.status_code, 400, msg=f"{url} -> {resp.status_code} {resp.text[:160]}")

    def test_export_returns_400_for_invalid_dates(self):
        resp = self.client.get(
            "/api/export/business?start=2026-01-01garbage&end=2026-01-31", headers=self.headers
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text[:160])

    def test_school_detail_school_id_ge_1(self):
        resp = self.client.get("/api/analytics/school/detail?school_id=0", headers=self.headers)
        self.assertEqual(resp.status_code, 422)

    def test_school_detail_not_found_returns_404(self):
        stats_service.clear_cache()
        with patch.object(stats_service, "_one", return_value=None), \
                patch.object(stats_service, "_query", return_value=[]):
            resp = self.client.get(
                "/api/analytics/school/detail?school_id=999999&start=2026-01-01&end=2026-01-31",
                headers=self.headers,
            )
        self.assertEqual(resp.status_code, 404, msg=resp.text[:200])

    def test_school_detail_missing_fields_no_keyerror(self):
        info = {"id": 1, "name": "测试学校"}
        tot = {"orders": 2, "gmv": 10.5, "refund_orders": 0}
        acc = {"accounts": 1}
        stats_service.clear_cache()
        with patch.object(stats_service, "_one", side_effect=[info, tot, acc]), \
                patch.object(stats_service, "_query", return_value=[]):
            out = stats_service.get_school_detail(1, 30, start="2026-01-01", end="2026-01-31")
        school = out["school"]
        self.assertEqual(school["school_name"], "测试学校")
        self.assertEqual(school["province_name"], "")
        self.assertEqual(school["city_name"], "")
        self.assertEqual(school["region_name"], "")
        self.assertEqual(school["promotion_type"], "")

    def test_school_detail_invalid_date_raises(self):
        stats_service.clear_cache()
        with self.assertRaises(ValueError):
            stats_service.get_school_detail(1, 30, start="2026-01-01garbage", end="2026-01-31")


class TestWave2Polish(unittest.TestCase):
    def test_dq_decimal_precision(self):
        from decimal import Decimal
        self.assertEqual(dq._decimal_diff(2.675, 2.0), Decimal("0.68"))
        self.assertEqual(dq._decimal_diff(0.3, 0.1), Decimal("0.20"))
        self.assertEqual(dq._decimal_diff(None, 0), Decimal("0.00"))

    def test_dq_checks_use_decimal_diff(self):
        with patch.object(dq, "_lock_conn") as mock_lock, patch.object(dq, "_conn") as mock_conn:
            lcur = mock_lock.return_value.cursor.return_value.__enter__.return_value
            lcur.fetchone.return_value = {"lk": 1}
            mock_conn.return_value.cursor.return_value.fetchall.side_effect = [
                [{"o0": 10, "g0": 2.675, "oc": 10, "gc": 2.675}],
                [{"o": 10, "g": 2.0, "so": 5, "po": 8, "pp": 6}],
                [{"o": 5}],
                [{"o": 8, "p": 6}],
            ]
            res = dq.run_checks("2026-12-20")
        by_name = {c["check_name"]: c for c in res["checks"]}
        self.assertEqual(by_name["日宽表-GMV"]["diff_value"], 0.68)
        self.assertFalse(by_name["日宽表-GMV"]["ok"])
        self.assertTrue(by_name["日宽表-订单数"]["ok"])

    def test_report_list_skips_directories_named_xlsx(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "fake.xlsx"))
            with open(os.path.join(d, "ok.xlsx"), "wb") as f:
                f.write(b"x")
            with patch.object(report_service, "REPORT_DIR", d):
                items = report_service.list_reports()
        self.assertEqual([x["file"] for x in items], ["ok.xlsx"])


if __name__ == "__main__":
    unittest.main()
