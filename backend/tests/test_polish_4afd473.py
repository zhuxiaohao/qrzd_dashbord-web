# -*- coding: utf-8 -*-
"""4afd473d 全站深水区打磨 Wave 1 单元测试。"""
import os
import sys
import unittest
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import auth_service  # noqa: E402
import dq  # noqa: E402
import followup_service  # noqa: E402
import report_service  # noqa: E402
import scheduler  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestPolish4afd473Wave1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_future_month_target_progress(self):
        stats_service.clear_cache()
        nxt_year = date.today().year + 1
        future_m = f"{nxt_year}-03"
        with patch.object(stats_service, "_query", return_value=[{"metric": "gmv", "target_value": 10000, "updated_by": "admin", "updated_at": None}]), \
             patch.object(stats_service, "_summary") as mock_summary:
            res = stats_service.get_target_progress(future_m)
        self.assertTrue(res["is_future"])
        self.assertEqual(res["elapsed_days"], 0)
        self.assertEqual(res["time_progress"], 0.0)
        self.assertIsNone(res["gmv"]["projected"])
        self.assertEqual(res["gmv"]["actual"], 0.0)
        self.assertFalse(mock_summary.called)

    def test_dq_busy_returns_429(self):
        lock_conn = MagicMock()
        lock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"lk": 0}
        with patch.object(dq, "_lock_conn", return_value=lock_conn), patch.object(dq, "_conn") as mock_conn:
            with self.assertRaises(dq.DqBusyError):
                dq.run_checks("2026-12-20")
            self.assertFalse(mock_conn.called)
        with patch.object(dq, "run_checks", side_effect=dq.DqBusyError("busy")):
            resp = self.client.post("/api/dq/run", headers=self.headers)
        self.assertEqual(resp.status_code, 429)

    def test_report_busy_returns_429(self):
        fake_lock = MagicMock()
        fake_lock.acquire.return_value = False
        with patch.object(report_service, "_REPORT_GEN_LOCK", fake_lock):
            with self.assertRaises(report_service.ReportBusyError):
                report_service.generate("weekly")
        with patch.object(report_service, "generate", side_effect=report_service.ReportBusyError("busy")):
            resp = self.client.post("/api/reports/generate", json={"kind": "weekly"}, headers=self.headers)
        self.assertEqual(resp.status_code, 429)

    def test_task_exception_sanitized(self):
        server.TASK.finish("reset", True)

        def boom():
            raise RuntimeError("SECRET_DB_PATH /etc/secret.conf SELECT * FROM secret")

        class SyncThread:
            def __init__(self, target, daemon=True):
                self._target = target

            def start(self):
                self._target()

        with patch("threading.Thread", SyncThread), patch.object(server.logger, "exception") as mock_log:
            ok = server._start_task("测试脱敏", boom)
        self.assertTrue(ok)
        self.assertTrue(mock_log.called)
        snap = server.TASK.snapshot(after_id=0)
        joined = "\n".join(x["msg"] for x in snap["logs"][-5:])
        self.assertIn("错误编号:", joined)
        self.assertNotIn("SECRET_DB_PATH", joined)
        self.assertNotIn("Traceback", joined)

    def test_analytics_routes_validate_date_range_400(self):
        for url in (
            "/api/analytics/business?start=2026-01-10&end=2026-01-01",
            "/api/analytics/product?start=2026-01-01",
            "/api/analytics/region?end=2026-01-01",
            "/api/analytics/channel?start=2020-01-01&end=2026-01-01",
            "/api/analytics/schools?start=2026-02-30&end=2026-03-01",
            "/api/analytics/unpaid/page?start=2026-01-01",
        ):
            resp = self.client.get(url, headers=self.headers)
            self.assertEqual(resp.status_code, 400, msg=f"{url} -> {resp.status_code}: {resp.text}")

    def test_target_validation_positive_and_integer_orders(self):
        for payload in (
            {"month": "2026-01", "orders": 0},
            {"month": "2026-01", "gmv": 0},
            {"month": "2026-01", "orders": 12.5},
        ):
            resp = self.client.post("/api/targets", json=payload, headers=self.headers)
            self.assertIn(resp.status_code, (400, 422), msg=f"{payload} -> {resp.status_code}")
        with self.assertRaises(ValueError):
            stats_service.save_target("2026-01", orders=12.5)
        with self.assertRaises(ValueError):
            stats_service.save_target("2026-01", gmv=0)

    def test_followup_upsert_uses_for_update(self):
        sqls = []
        cur = MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchone.return_value = {"status": "pending"}
        cur.execute.side_effect = lambda sql, args=None: sqls.append(sql)
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch("core_service.get_db_connection", return_value=conn):
            followup_service.upsert_followup("silent_merchant", "M1", "测试", "following", "op", "note", "admin")
        self.assertTrue(sqls and "FOR UPDATE" in sqls[0], msg=f"sqls={sqls}")

    def test_scheduler_report_uses_db_lock(self):
        executed = []
        lock_conn = MagicMock()
        lock_cur = lock_conn.cursor.return_value.__enter__.return_value
        lock_cur.fetchone.return_value = {"lk": 0}
        with patch("core_service.get_db_connection", return_value=lock_conn) as mock_db, \
             patch.object(scheduler, "_persist_state"):
            fn = scheduler._record("last_weekly_report", group="report")(lambda: executed.append(1))
            fn()
        self.assertEqual(executed, [])
        self.assertTrue(mock_db.called)
        self.assertEqual(mock_db.call_args.kwargs.get("pooled"), False)
        first_call = lock_cur.execute.call_args_list[0]
        self.assertIn("GET_LOCK", first_call.args[0])
        self.assertEqual(first_call.args[1], ("qrzd_report_gen",))


if __name__ == "__main__":
    unittest.main()
