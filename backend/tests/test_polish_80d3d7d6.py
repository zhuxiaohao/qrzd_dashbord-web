# -*- coding: utf-8 -*-
"""80d3d7d6 全栈深水区打磨回归单元测试（T01 / T02 / T03）。"""
import glob
import io
import os
import re
import sys
import time
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pandas as pd
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import audit_service  # noqa: E402
import auth_service  # noqa: E402
import channel_adapters  # noqa: E402
import core_service  # noqa: E402
import dq  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402
import user_service  # noqa: E402


def _strip_sql_comments(sql: str) -> str:
    """移除 -- 单行注释与 /* */ 块注释，便于静态检查 SQL 函数调用。"""
    no_block = re.sub(r"/\*.*?\*/", "", sql, flags=re.S)
    lines = []
    for line in no_block.splitlines():
        if line.lstrip().startswith("--"):
            continue
        lines.append(re.sub(r"--[^\n]*$", "", line))
    return "\n".join(lines)


class TestPolish80d3d7d6(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.headers = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}

    def test_refresh_sql_pins_curdate_once(self):
        sql_dir = os.path.join(BACKEND_DIR, "sql")
        targets = sorted(set(
            glob.glob(os.path.join(sql_dir, "*refresh*.sql"))
            + [os.path.join(sql_dir, "27_product_perf_tables.sql")]
        ))
        self.assertTrue(targets, "未找到 SQL 刷新脚本")
        for path in targets:
            with open(path, encoding="utf-8") as f:
                cleaned = _strip_sql_comments(f.read())
            hits = re.findall(r"\bCURDATE\s*\(\s*\)", cleaned, flags=re.I)
            self.assertLessEqual(len(hits), 1, msg=f"{os.path.basename(path)} CURDATE() 出现 {len(hits)} 次")
            if len(hits) == 1:
                self.assertRegex(
                    cleaned,
                    r"(?i)\bSET\s+@\w+\s*=\s*CURDATE\s*\(\s*\)",
                    msg=f"{os.path.basename(path)} 的 CURDATE() 未固化到 SET @var = CURDATE()",
                )

    def test_verify_password_rejects_oversized_without_hashing(self):
        long_pw = "A" * (auth_service.MAX_PASSWORD_LEN + 1)
        with patch.object(auth_service, "hash_password") as mock_hash:
            self.assertFalse(auth_service.verify_password(long_pw, "00" * 16, "11" * 32))
            mock_hash.assert_not_called()

    def test_check_revoked_jti_db_enforces_lru_cap(self):
        future_exp = int(time.time()) + 3600
        cur = MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchone.return_value = {"expires_at": future_exp}
        conn = MagicMock()
        conn.cursor.return_value = cur
        auth_service.clear_revoked_tokens()
        try:
            with patch.object(auth_service, "_IS_DEV_OR_TEST", False), \
                 patch.dict(core_service.DB_CONFIG, {"host": "127.0.0.1"}), \
                 patch.object(core_service, "get_db_connection", return_value=conn):
                for i in range(auth_service.REVOKED_MAX_KEYS + 50):
                    self.assertTrue(auth_service._check_revoked_jti_db(f"jti-cap-{i}"))
            self.assertLessEqual(len(auth_service._REVOKED_JTIS), auth_service.REVOKED_MAX_KEYS)
        finally:
            auth_service.clear_revoked_tokens()

    def test_expired_token_skips_db_revocation_check(self):
        import json
        payload = {"u": "admin", "r": "admin", "id": 1, "exp": int(time.time()) - 10, "jti": "expired-jti"}
        body = auth_service._b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        tok = f"{body}.{auth_service._sign(body)}"
        with patch.object(auth_service, "_check_revoked_jti_db") as mock_db:
            self.assertIsNone(auth_service._decode_payload(tok, verify_exp=True))
            mock_db.assert_not_called()

    def test_change_own_password_uses_for_update(self):
        salt, pw_hash = auth_service.hash_password("OldPass123")
        sqls = []
        cur = MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchone.return_value = {
            "id": 2, "username": "ops", "display_name": "运营",
            "password_salt": salt, "password_hash": pw_hash,
            "is_superadmin": 0, "status": 1, "menu_permissions": "[]",
        }
        cur.execute.side_effect = lambda sql, args=None: sqls.append(sql)
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(user_service, "_conn", return_value=conn), \
             patch.object(auth_service, "invalidate_user_cache"):
            user_service.change_own_password({"username": "ops"}, "OldPass123", "NewPass456")
        self.assertTrue(sqls and "FOR UPDATE" in sqls[0], msg=f"sqls={sqls}")

    def test_audit_get_users_and_invalid_method(self):
        self.assertTrue(audit_service.should_audit("GET", "/api/users"))
        with self.assertRaises(ValueError):
            audit_service.page(method="INVALID")
        resp = self.client.get("/api/audit/page?method=INVALID", headers=self.headers)
        self.assertEqual(resp.status_code, 400)

    def test_item_press_map_does_not_cache_empty(self):
        stats_service.clear_cache()
        try:
            with patch.object(stats_service, "_query", side_effect=[[], [{"name": "书A", "press": "社A"}]] ) as mock_q:
                self.assertEqual(stats_service._item_press_map(), {})
                self.assertEqual(stats_service._item_press_map(), {"书A": "社A"})
                self.assertEqual(stats_service._item_press_map(), {"书A": "社A"})
                self.assertEqual(mock_q.call_count, 2)
        finally:
            stats_service.clear_cache()

    def test_get_region_page_rejects_invalid_level(self):
        with self.assertRaises(ValueError):
            stats_service.get_region_page(level="district")

    def test_write_detail_sheets_decimal_exact_sum(self):
        rows = [
            {"付款时间": "2026-01-05 10:00:00", "订单金额": Decimal("0.10"), "退款金额": Decimal("0.00"), "商户金额": Decimal("0.09"), "平台服务费": Decimal("0.01")},
            {"付款时间": "2026-01-06 10:00:00", "订单金额": Decimal("0.20"), "退款金额": Decimal("0.00"), "商户金额": Decimal("0.18"), "平台服务费": Decimal("0.02")},
            {"付款时间": "2026-02-05 10:00:00", "订单金额": Decimal("1.005"), "退款金额": Decimal("0.00"), "商户金额": Decimal("0.90"), "平台服务费": Decimal("0.105")},
        ]
        df = pd.DataFrame(rows)
        self.assertEqual(channel_adapters._dec_sum(df["订单金额"]), Decimal("1.31"))
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            channel_adapters.write_detail_sheets(writer, df, "付款时间", split_by_month=True, summary_total=True)
        buf.seek(0)
        summary = pd.read_excel(buf, sheet_name="月度汇总")
        self.assertEqual(summary.loc[0, "订单总额"], 0.3)
        self.assertEqual(summary.loc[1, "订单总额"], 1.01)
        self.assertEqual(summary.loc[2, "月份"], "总计")
        self.assertEqual(summary.loc[2, "订单总额"], 1.31)
        self.assertEqual(summary.loc[2, "平台服务费"], 0.14)

    def test_sanitize_df_cells_handles_columns(self):
        df = pd.DataFrame([{"=SUM(A1)": "+1+1", "普通列": "@cmd"}])
        out = channel_adapters._sanitize_df_cells(df)
        self.assertTrue(str(out.columns[0]).startswith("'="))
        self.assertTrue(str(out.iloc[0, 0]).startswith("'+"))
        self.assertTrue(str(out.iloc[0, 1]).startswith("'@"))

    def test_start_task_releases_lock_when_target_skips_finish(self):
        server.TASK.reset()
        try:
            started = server._start_task("测试无finish任务", lambda: None)
            self.assertTrue(started)
            deadline = time.time() + 1.5
            while server.TASK.snapshot()["running"] and time.time() < deadline:
                time.sleep(0.02)
            snap = server.TASK.snapshot()
            self.assertFalse(snap["running"])
            self.assertFalse(snap["success"])
        finally:
            server.TASK.reset()

    def test_dq_insert_rows_keeps_decimal(self):
        captured = {}
        cur = MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchall.side_effect = [
            [{"o0": 1, "g0": Decimal("10.05"), "oc": 1, "gc": Decimal("10.05")}],
            [{"o": 1, "g": Decimal("10.04"), "so": 1, "po": 1, "pp": 1}],
            [{"o": 1}],
            [{"o": 1, "p": 1}],
        ]
        cur.executemany.side_effect = lambda sql, rows: captured.setdefault("rows", list(rows))
        conn = MagicMock()
        conn.cursor.return_value = cur
        lock_cur = MagicMock()
        lock_cur.__enter__.return_value = lock_cur
        lock_cur.fetchone.return_value = {"lk": 1}
        lock_conn = MagicMock()
        lock_conn.cursor.return_value = lock_cur
        with patch.object(dq, "_conn", return_value=conn), \
             patch.object(dq, "_lock_conn", return_value=lock_conn):
            res = dq.run_checks(date(2026, 1, 10))
        self.assertIn("rows", captured)
        gmv_row = [r for r in captured["rows"] if r[1] == "日宽表-GMV"][0]
        self.assertIsInstance(gmv_row[2], Decimal)
        self.assertIsInstance(gmv_row[3], Decimal)
        self.assertIsInstance(gmv_row[4], Decimal)
        self.assertEqual(gmv_row[4], Decimal("0.01"))
        json_gmv = [c for c in res["checks"] if c["check_name"] == "日宽表-GMV"][0]
        self.assertIsInstance(json_gmv["wide_value"], float)


if __name__ == "__main__":
    unittest.main()
