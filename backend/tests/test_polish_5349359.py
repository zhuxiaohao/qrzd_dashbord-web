# -*- coding: utf-8 -*-
"""5349359f 深度打磨 Wave 1-2 回归测试。"""
import os
import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import channel_adapters  # noqa: E402
import core_service  # noqa: E402
import export_service  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestPolish5349359(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_export_busy_vs_runtime_error_isolation(self):
        with patch.object(export_service, "build_export", side_effect=export_service.ExportBusyError("繁忙")):
            resp = self.client.get("/api/export/annual", headers=self.headers)
        self.assertEqual(resp.status_code, 429)
        self.assertIn("繁忙", resp.json()["detail"])

        with patch.object(export_service, "build_export", side_effect=RuntimeError("DB_HIT")):
            resp = self.client.get("/api/export/annual", headers=self.headers)
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn("DB_HIT", resp.text)

    def test_export_semaphore_raises_export_busy_error(self):
        sem = MagicMock()
        sem.acquire.return_value = False
        with patch.object(export_service, "_EXPORT_SEMAPHORE", sem):
            with self.assertRaises(export_service.ExportBusyError):
                export_service.build_export("annual")

    def test_sanitize_spreadsheet_cell_unicode_whitespace_and_bom(self):
        for payload in ("\xa0=1+1", "\u3000=1+1", "\ufeff=1+1", "\tcmd", " \ufeff+1", "-2+3", "@SUM(A1)"):
            out = core_service.sanitize_spreadsheet_cell(payload)
            self.assertTrue(out.startswith("'"), msg=f"{payload!r} 未被转义: {out!r}")
        self.assertEqual(core_service.sanitize_spreadsheet_cell(123), 123)
        self.assertEqual(core_service.sanitize_spreadsheet_cell(12.5), 12.5)
        self.assertEqual(core_service.sanitize_spreadsheet_cell(Decimal("1.25")), Decimal("1.25"))
        self.assertEqual(core_service.sanitize_spreadsheet_cell("正常商户"), "正常商户")

    def test_get_alerts_links_are_valid(self):
        stats_service.clear_cache()
        y = date.today() - timedelta(days=1)
        prev_rows = [{"stat_date": y - timedelta(days=i), "orders": 100, "gmv": 10000} for i in range(1, 5)]
        prev_rows.append({"stat_date": y, "orders": 20, "gmv": 1000})

        def fake_query(sql, args=None):
            if "qrzd_stats_daily" in sql and "stat_date BETWEEN" in sql:
                return prev_rows
            if "SUM(gmv) AS gmv" in sql and "qrzd_stats_merchant_daily" in sql:
                return [{"merchant_no": "M1", "name": "沉默测试商户", "gmv": 50000}]
            if "DISTINCT merchant_no" in sql:
                return []
            if "qrzd_stats_subscription" in sql:
                return []
            return []

        fake_tg = {
            "is_current": True,
            "time_progress": 60.0,
            "gmv": {"has_target": True, "completion": 30.0, "actual": 3000, "target": 10000, "projected": 5000},
        }
        with patch.object(stats_service, "_query", side_effect=fake_query), \
             patch.object(stats_service, "_one", return_value={}), \
             patch.object(stats_service, "get_target_progress", return_value=fake_tg):
            res = stats_service.get_alerts()

        links = {a["category"]: a["link"] for a in res["alerts"]}
        self.assertEqual(links.get("销售"), "/business")
        self.assertEqual(links.get("商户"), "/silent_merchants")
        self.assertEqual(links.get("目标"), "/targets")
        self.assertNotIn("/workbench", links.values())
        stats_service.clear_cache()

    def test_export_validates_explicit_date_params(self):
        for topic in ("annual", "silent_merchants"):
            with self.assertRaises(ValueError):
                export_service.build_export(topic, start="INVALID", end="2026-99-99")
            resp = self.client.get(f"/api/export/{topic}?start=INVALID&end=2026-99-99", headers=self.headers)
            self.assertEqual(resp.status_code, 400, msg=f"{topic} -> {resp.status_code}")

    def test_start_task_releases_lock_if_thread_start_fails(self):
        server.TASK.finish("reset", True)
        with patch("threading.Thread.start", side_effect=RuntimeError("thread boom")):
            with self.assertRaises(RuntimeError):
                server._start_task("测试任务", lambda: None)
        self.assertFalse(server.TASK.running)

    def test_channel_adapter_merchants_handles_none_name(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            {"merchant_id": "M1", "merchant_name": None},
            {"merchant_id": "M2", "merchant_name": "测试出版社"},
        ]
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cursor
        conn.cursor.return_value.__exit__.return_value = False
        adapter = channel_adapters.AbcAdapter()
        rows = adapter.merchants(conn, merchant_filter="测试", log=lambda *a, **kw: None)
        self.assertEqual([r["merchant_id"] for r in rows], ["M2"])

    def test_empty_string_rejected_for_month_and_report_kind(self):
        with patch.object(stats_service, "_conn") as mock_conn:
            r1 = self.client.post("/api/targets", json={"month": "", "orders": 10}, headers=self.headers)
            r2 = self.client.get("/api/targets?month=", headers=self.headers)
        self.assertEqual(r1.status_code, 400)
        self.assertEqual(r2.status_code, 400)
        self.assertFalse(mock_conn.called)

        r3 = self.client.post("/api/reports/generate", json={"kind": ""}, headers=self.headers)
        self.assertEqual(r3.status_code, 400)

    def test_enum_whitelists_reject_invalid_values(self):
        for path in (
            "/api/analytics/user/frequency?scope=INVALID",
            "/api/analytics/region/rank?level=INVALID",
            "/api/audit/page?method=INVALID",
        ):
            resp = self.client.get(path, headers=self.headers)
            self.assertEqual(resp.status_code, 400, msg=f"{path} -> {resp.status_code}")

    def test_task_detail_validates_merchant_before_starting(self):
        payload = {
            "start_date": "2026-11-01",
            "end_date": "2026-11-30",
            "merchant_name": "不存在的测试商户（农行）",
        }
        with patch.object(server, "load_merchant_mapping", return_value={"mapping": {"正常商户（农行）": {"id": "1", "channel": "abc"}}}), \
             patch.object(server, "_start_task") as mock_start:
            resp = self.client.post("/api/task/detail", json=payload, headers=self.headers)
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(mock_start.called)


if __name__ == "__main__":
    unittest.main()
