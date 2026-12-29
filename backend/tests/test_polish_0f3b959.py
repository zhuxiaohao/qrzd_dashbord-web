# -*- coding: utf-8 -*-
"""0f3b9591 二轮深水区打磨回归单元测试。"""
import os
import sys
import tempfile
import unittest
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
import dq  # noqa: E402
import followup_service  # noqa: E402
import report_service  # noqa: E402
import server  # noqa: E402
import user_service  # noqa: E402


class TestPolish0f3b959(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_revoked_jti_db_error_raises_503_when_requested(self):
        with patch.object(auth_service, "_IS_DEV_OR_TEST", False), \
             patch.dict(core_service.DB_CONFIG, {"host": "127.0.0.1"}), \
             patch.object(core_service, "get_db_connection", side_effect=RuntimeError("db down")):
            self.assertTrue(auth_service._check_revoked_jti_db("jti-1", raise_on_db_error=False))
            with self.assertRaises(auth_service.AuthUnavailableError):
                auth_service._check_revoked_jti_db("jti-1", raise_on_db_error=True)

    def test_refresh_token_db_unavailable_returns_503(self):
        with patch.object(auth_service, "refresh_token_with_user", side_effect=auth_service.AuthUnavailableError("db down")):
            resp = self.client.post("/api/auth/refresh", headers=self.headers)
        self.assertEqual(resp.status_code, 503)

    def test_reset_password_and_delete_user_use_for_update(self):
        for fn in (
            lambda: user_service.reset_password({"username": "admin", "is_superadmin": True}, 2, "NewPass123"),
            lambda: user_service.delete_user({"username": "admin", "is_superadmin": True}, 2),
        ):
            sqls = []
            cur = MagicMock()
            cur.__enter__.return_value = cur
            cur.fetchone.return_value = {"id": 2, "username": "ops", "is_superadmin": 0, "status": 1}
            cur.execute.side_effect = lambda sql, args=None: sqls.append(sql)
            conn = MagicMock()
            conn.cursor.return_value = cur
            with patch.object(user_service, "_conn", return_value=conn), \
                 patch.object(auth_service, "invalidate_user_cache"):
                fn()
            self.assertTrue(sqls and "FOR UPDATE" in sqls[0], msg=f"sqls={sqls}")

    def test_password_policy_and_disabled_self_change(self):
        with self.assertRaises(ValueError):
            user_service._validate_password("onlyletters")
        with self.assertRaises(ValueError):
            user_service._validate_password("123456789")
        cur = MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchone.return_value = {"id": 2, "username": "ops", "status": 0, "password_salt": "s", "password_hash": "h"}
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(user_service, "_conn", return_value=conn):
            with self.assertRaises(ValueError):
                user_service.change_own_password({"username": "ops"}, "OldPass123", "NewPass456")

    def test_report_service_uses_db_lock_and_validates_kind(self):
        with self.assertRaises(ValueError):
            report_service.generate("daily")
        lock_conn = MagicMock()
        lock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"lk": 0}
        with patch.object(report_service, "_lock_conn", return_value=lock_conn):
            with self.assertRaises(report_service.ReportBusyError):
                report_service.generate("weekly")

    def test_channel_adapters_return_false_when_save_fails(self):
        fake_adapter = MagicMock()
        fake_adapter.label = "农行"
        fake_adapter.key = "abc"
        fake_adapter.identity_file = "id.csv"
        fake_adapter.income_file_prefix = "农行"
        fake_adapter.identity_rows.return_value = [{
            "name": "A", "merchant_id": "M1", "tax_id": "T1", "address": "",
            "acc_no": "", "contact_name": "", "contact_phone": "", "start_op": "",
        }]
        fake_adapter.income_merchants.return_value = [{"merchant_no": "M1", "merchant_name": "A", "tax_id": "T1"}]
        fake_adapter.income_summary.return_value = {}
        with patch.object(core_service, "get_db_connection", return_value=MagicMock()), \
             patch.object(core_service, "save_standard_csv", return_value=False):
            self.assertFalse(channel_adapters.generate_identity(fake_adapter, "2026-01-01", "2026-01-31", {}, output_dir=tempfile.gettempdir()))
            self.assertFalse(channel_adapters.generate_income(fake_adapter, "2026-01-01", "2026-01-31", {}, output_dir=tempfile.gettempdir()))

    def test_merge_income_df_empty_tax_first_still_merges(self):
        inc_col = core_service.INCOME_DECIMAL_COLS[0]
        df1 = pd.DataFrame([{
            "名称（姓名）": "测试书店",
            "统一社会信用代码（纳税人识别号）": "",
            inc_col: "10.00",
        }])
        df2 = pd.DataFrame([{
            "名称（姓名）": "测试书店",
            "统一社会信用代码（纳税人识别号）": "91330000123456789X",
            inc_col: "20.00",
        }])
        out = core_service.merge_income_df(df1, df2, ["序号", "名称（姓名）", "统一社会信用代码（纳税人识别号）", inc_col])
        self.assertEqual(len(out), 1)
        self.assertEqual(out.loc[0, "统一社会信用代码（纳税人识别号）"], "91330000123456789X")
        self.assertEqual(out.loc[0, inc_col], "30")

    def test_merge_tax_reports_raises_on_unreadable_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "农行-《平台内的经营者和从业人员身份信息报送表》导入模板.csv")
            with open(bad, "wb") as f:
                f.write(b"\xff\xfe\x00\x00")
            with patch("pandas.read_csv", side_effect=UnicodeDecodeError("utf-8", b"", 0, 1, "bad")):
                with self.assertRaises(RuntimeError):
                    core_service.merge_tax_reports(tax_output_dir=tmp)

    def test_inner_task_exception_sanitized(self):
        server.TASK.finish("reset", True)

        class SyncThread:
            def __init__(self, target, daemon=True):
                self._target = target

            def start(self):
                self._target()

        with patch("threading.Thread", SyncThread), \
             patch.object(core_service, "generate_abc_identity", side_effect=RuntimeError("LEAK_SQL_SECRET")), \
             patch.object(server.logger, "exception"):
            req = server.TaskRequest(start_date="2026-01-01", end_date="2026-01-31", mode="abc")
            resp = server.api_task_tax(req)
        self.assertTrue(resp["ok"])
        joined = "\n".join(x["msg"] for x in server.TASK.snapshot(after_id=0)["logs"][-5:])
        self.assertIn("错误编号:", joined)
        self.assertNotIn("LEAK_SQL_SECRET", joined)

    def test_dq_rollback_on_error_and_followup_three_attempts(self):
        lock_conn = MagicMock()
        lock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"lk": 1}
        conn = MagicMock()
        conn.cursor.return_value.execute.side_effect = RuntimeError("insert fail")
        with patch.object(dq, "_lock_conn", return_value=lock_conn), patch.object(dq, "_conn", return_value=conn):
            with self.assertRaises(RuntimeError):
                dq.run_checks("2026-12-20")
        self.assertTrue(conn.rollback.called)

        cur = MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchone.return_value = None
        cur.execute.side_effect = [None, Exception(1213, "Deadlock"), None, Exception(1213, "Deadlock"), None, None, None]
        fconn = MagicMock()
        fconn.cursor.return_value = cur
        with patch("core_service.get_db_connection", return_value=fconn), patch("time.sleep"):
            out = followup_service.upsert_followup("silent_merchant", "M1", "测试", "following", "op", "note", "admin")
        self.assertEqual(out["status"], "following")
        self.assertEqual(fconn.rollback.call_count, 2)

    def test_reports_download_400_vs_404_and_rfc6266(self):
        r_bad = self.client.get("/api/reports/download?file=bad.txt", headers=self.headers)
        self.assertEqual(r_bad.status_code, 400)
        r_miss = self.client.get("/api/reports/download?file=missing.xlsx", headers=self.headers)
        self.assertEqual(r_miss.status_code, 404)
        cd = server._content_disposition("经营周报_20261228.xlsx")
        self.assertIn('filename="', cd)
        self.assertIn("filename*=UTF-8''", cd)
        self.assertTrue(cd.split("filename*=UTF-8''")[0].isascii())


if __name__ == "__main__":
    unittest.main()
