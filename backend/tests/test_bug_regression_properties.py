# -*- coding: utf-8 -*-
"""历史 Bug 与隐式不变量属性回归测试（PT-R01 ~ PT-R17，零新增依赖，固定种子可复现）。"""
import os
import random
import string
import sys
import time
import unittest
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

import audit_service  # noqa: E402
import auth_service  # noqa: E402
import channel_adapters  # noqa: E402
import core_service  # noqa: E402
import dq  # noqa: E402
import export_service  # noqa: E402
import followup_service  # noqa: E402
import scheduler  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402
import user_service  # noqa: E402


class TestBugRegressionProperties(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(20261229)
        self.client = TestClient(server.app)

    def _mock_conn(self, cursor):
        conn = MagicMock()
        ctx = MagicMock()
        ctx.__enter__.return_value = cursor
        ctx.__exit__.return_value = False
        conn.cursor.return_value = ctx
        return conn

    def test_ptr01_self_rename_unpacks_and_orders_create_before_revoke(self):
        """PT-R01：自改登录名必须先查询解包并签发新 Token，再吊销旧 Token。"""
        actor = {
            "id": 7, "username": "oldname", "display_name": "测试",
            "is_superadmin": True, "role": "admin",
            "pages": list(auth_service.ALL_MENU_KEYS), "pw_fp": "fp",
        }
        tok = auth_service.create_token(actor)
        for idx in range(5):
            new_name = f"newname_{idx}"
            seq = []
            with patch.object(auth_service, "verify_token_with_exp", return_value=(actor, int(time.time()) + 3600)), \
                 patch.object(user_service, "update_user", return_value={"id": 7, "username": new_name, "is_superadmin": True, "status": 1, "menu_permissions": []}), \
                 patch.object(auth_service, "_get_cached_user_row", return_value=({"id": 7, "username": new_name, "password_salt": "s", "password_hash": "h", "is_superadmin": 1, "status": 1, "menu_permissions": "[]"}, None)), \
                 patch.object(auth_service, "create_token", side_effect=lambda u: (seq.append("create"), f"tok-{new_name}")[1]), \
                 patch.object(auth_service, "revoke_token_jti", side_effect=lambda t: seq.append("revoke")):
                r = self.client.put("/api/users/7", json={"username": new_name}, headers={"Authorization": f"Bearer {tok}"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(seq, ["create", "revoke"])
            self.assertEqual(r.json()["token"], f"tok-{new_name}")

    def test_ptr02_export_topic_hyphen_underscore_equivalence(self):
        """PT-R02：所有导出主题连字符与下划线别名归一化等价。"""
        for topic in list(export_service._BUILDERS.keys()):
            mock_fn = MagicMock(return_value=(b"ok", f"{topic}.xlsx"))
            with patch.dict(export_service._BUILDERS, {topic: mock_fn}):
                if topic == "unrenewed":
                    d1, f1 = export_service.build_export(topic, month="2026-01")
                    d2, f2 = export_service.build_export(topic.replace("_", "-"), month="2026-01")
                else:
                    d1, f1 = export_service.build_export(topic, days=30)
                    d2, f2 = export_service.build_export(topic.replace("_", "-").upper(), days=30)
            self.assertEqual((d1, f1), (d2, f2))
            self.assertEqual(mock_fn.call_count, 2)

    def test_ptr03_date_range_rejects_half_open_reversed_and_invalid_calendar(self):
        """PT-R03：随机半开、倒序与非法日历日期全部抛 ValueError。"""
        for bad in [
            ("2026-01-01", None), (None, "2026-01-01"),
            ("2026-01-01", "   "), ("   ", "2026-01-01"),
            ("2026-02-31", "2026-03-01"), ("2026-02-29", "2026-03-01"),
            ("2026-05-10", "2026-05-01"),
        ]:
            with self.assertRaises(ValueError, msg=str(bad)):
                stats_service.validate_date_range_params(bad[0], bad[1])
        for _ in range(50):
            d1 = date(2025, 1, 1) + timedelta(days=self.rng.randint(1, 300))
            d2 = d1 - timedelta(days=self.rng.randint(1, 30))
            with self.assertRaises(ValueError):
                stats_service.validate_date_range_params(d1.isoformat(), d2.isoformat())
            with self.assertRaises(ValueError):
                audit_service.page(start=d1.isoformat(), end=d2.isoformat())

    def test_ptr04_unknown_channel_and_level_rejected(self):
        """PT-R04：随机未知 channel/level 一律抛 ValueError，不静默放行全量。"""
        with patch.object(stats_service, "_cache", return_value=[]):
            for _ in range(30):
                bad_ch = "x" + "".join(self.rng.choices(string.ascii_lowercase, k=5))
                with self.assertRaises(ValueError):
                    stats_service.get_merchants_page(channel=bad_ch)
                with self.assertRaises(ValueError):
                    stats_service.get_silent_merchants(channel=bad_ch)
                with self.assertRaises(ValueError):
                    stats_service.get_silent_merchants(level=bad_ch)

    def test_ptr05_search_q_length_bounded_by_100(self):
        """PT-R05：超 100 字符搜索词 q 在接口层被 422 拦截。"""
        admin_tok = auth_service.create_token(auth_service.public_user("admin"))
        headers = {"Authorization": f"Bearer {admin_tok}"}
        long_q = "a" * 101
        for path in ("/api/users", "/api/stats/merchants", "/api/stats/silent-merchants", "/api/audit/page"):
            r = self.client.get(path, params={"q": long_q}, headers=headers)
            self.assertEqual(r.status_code, 422, f"{path} should reject len>100")

    def test_ptr06_builtin_admin_cannot_be_demoted_renamed_or_deleted(self):
        """PT-R06：即便存在多名超管，内置 admin 也不可降级、改名或删除。"""
        admin_row = {
            "id": 1, "username": "admin", "display_name": "内置超管",
            "is_superadmin": 1, "status": 1, "menu_permissions": "[]", "remark": "",
        }
        actor = {"username": "other_sa", "is_superadmin": True, "pages": list(auth_service.ALL_MENU_KEYS)}
        cur = MagicMock()
        cur.fetchone.return_value = dict(admin_row)
        cur.fetchall.return_value = [{"id": 1}, {"id": 2}]
        conn = self._mock_conn(cur)
        with patch.object(user_service, "_conn", return_value=conn):
            with self.assertRaisesRegex(ValueError, "内置超级管理员"):
                user_service.update_user(actor, 1, {"is_superadmin": False})
            with self.assertRaisesRegex(ValueError, "内置超级管理员"):
                user_service.update_user(actor, 1, {"username": "root2"})
            with self.assertRaisesRegex(ValueError, "内置超级管理员"):
                user_service.delete_user(actor, 1)

    def test_ptr07_update_user_locks_target_row_for_update(self):
        """PT-R07：update_user 事务首读必须使用 FOR UPDATE 锁定目标行，防止非超管覆盖提权。"""
        cur = MagicMock()
        cur.fetchone.return_value = {
            "id": 9, "username": "u9", "display_name": "U9",
            "is_superadmin": 0, "status": 1, "menu_permissions": '["dashboard"]', "remark": "",
        }
        conn = self._mock_conn(cur)
        actor = {"username": "sa", "is_superadmin": True, "pages": list(auth_service.ALL_MENU_KEYS)}
        with patch.object(user_service, "_conn", return_value=conn):
            user_service.update_user(actor, 9, {"display_name": "U9-new"})
        first_sql = str(cur.execute.call_args_list[0].args[0])
        self.assertIn("FOR UPDATE", first_sql)

    def test_ptr08_revoked_jtis_strictly_bounded(self):
        """PT-R08：向 _REVOKED_JTIS 灌入超过容量上限的未过期 JTI 时严格 LRU 淘汰，无内存无限膨胀。"""
        auth_service.clear_revoked_tokens()
        with patch.object(auth_service, "REVOKED_MAX_KEYS", 64), \
             patch.object(auth_service, "_persist_revoked_jti", return_value=None):
            base_exp = int(time.time()) + 3600
            for i in range(200):
                tok_payload = f'{{"u":"a","exp":{base_exp},"jti":"jti-{i}"}}'
                tok = f"{auth_service._b64e(tok_payload.encode())}.{auth_service._sign(auth_service._b64e(tok_payload.encode()))}"
                auth_service.revoke_token_jti(tok)
            self.assertLessEqual(len(auth_service._REVOKED_JTIS), 64)
        auth_service.clear_revoked_tokens()

    def test_ptr09_oversized_password_rejected_before_pbkdf2(self):
        """PT-R09：登录与改密接口遇到 >64 位密码直接拒绝，绝不调用 PBKDF2。"""
        huge_pw = "x" * 5000
        with patch.object(auth_service, "verify_password", side_effect=AssertionError("PBKDF2 should NOT run")):
            ok_user, reason = auth_service.authenticate_detail("admin", huge_pw)
            self.assertIsNone(ok_user)
            self.assertEqual(reason, auth_service.AUTH_INVALID)
            r = self.client.post("/api/auth/login", json={"username": "admin", "password": huge_pw})
            self.assertEqual(r.status_code, 401)
            tok = auth_service.create_token(auth_service.public_user("admin"))
            r2 = self.client.post("/api/auth/change-password", json={"old_password": huge_pw, "new_password": "newpassword123"}, headers={"Authorization": f"Bearer {tok}"})
            self.assertEqual(r2.status_code, 400)

    def test_ptr10_auth_guard_returns_503_on_db_blip(self):
        """PT-R10：DB 瞬断时 auth_guard 返回 503，不返回 401 踢出在线用户。"""
        tok = auth_service.create_token(auth_service.public_user("admin"))
        with patch.object(auth_service, "_get_cached_user_row", return_value=(None, RuntimeError("db timeout"))):
            r = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(r.status_code, 503)

    def test_ptr11_report_category_permission_fail_closed(self):
        """PT-R11：未知 category 或越权访问报表目录一律返回 403（Fail-Closed）。"""
        tax_only = auth_service.sanitize_public_user({"username": "tx", "is_superadmin": False, "role": "user", "pages": ["tax"], "pw_fp": "fp"})
        tok = auth_service.create_token(tax_only)
        with patch.object(auth_service, "verify_token_with_exp", return_value=(tax_only, int(time.time()) + 3600)):
            r_unknown = self.client.get("/api/files", params={"category": "secrets"}, headers={"Authorization": f"Bearer {tok}"})
            self.assertEqual(r_unknown.status_code, 403)
            r_detail = self.client.get("/api/files", params={"category": "detail"}, headers={"Authorization": f"Bearer {tok}"})
            self.assertEqual(r_detail.status_code, 403)

    def test_ptr12_formula_injection_blocks_zero_width_and_preserves_numbers(self):
        """PT-R12：剥离零宽/BOM/控制字符前导后中和公式；数值型负数原样保留。"""
        for prefix in ("", " ", "\t", "\ufeff", "\u200b", "\u200c", "\x00", "\u200b\ufeff "):
            for op in ("=", "+", "-", "@"):
                val = f"{prefix}{op}1+1"
                out = core_service.sanitize_spreadsheet_cell(val)
                self.assertTrue(out.startswith("'"), f"bypass for {repr(val)} -> {repr(out)}")
        for num in (-100, -12.34, Decimal("-99.95"), 0, 42):
            self.assertEqual(core_service.sanitize_spreadsheet_cell(num), num)

    def test_ptr13_menu_permissions_normalization_idempotent(self):
        """PT-R13：菜单权限归一化具有幂等性，且永不含未知键。"""
        valid = set(auth_service.ALL_MENU_KEYS)
        pool = auth_service.ALL_MENU_KEYS + ["evil", "__admin__", "", None, 123]
        for _ in range(100):
            sample = [self.rng.choice(pool) for _ in range(self.rng.randint(0, 15))]
            n1 = auth_service.normalize_menu_permissions(sample)
            n2 = auth_service.normalize_menu_permissions(n1)
            self.assertEqual(n1, n2)
            self.assertTrue(set(n1).issubset(valid))

    def test_ptr14_empty_error_map_not_long_cached(self):
        """PT-R14：异常产生的空映射返回 ttl=0，不被长期缓存 600s。"""
        stats_service.clear_cache()
        calls = {"n": 0}
        def fail_once():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient db error")
            return [{"merchant_id": "M1"}]
        with patch.object(core_service, "get_abc_merchants", side_effect=fail_once), \
             patch.object(core_service, "get_llpay_merchants", return_value=[]):
            m1 = stats_service._merchant_channel_map()
            m2 = stats_service._merchant_channel_map()
        self.assertEqual(m1, {})
        self.assertEqual(m2, {"M1": "abc"})
        stats_service.clear_cache()

    def test_ptr15_merge_income_df_exact_conservation_property(self):
        """PT-R15：优化后列式 merge_income_df 在随机双渠道数据上严格金额与笔数守恒。"""
        headers = ["序号", "名称（姓名）", "统一社会信用代码（纳税人识别号）",
                   core_service.INCOME_DECIMAL_COLS[0], core_service.INCOME_DECIMAL_COLS[1],
                   core_service.INCOME_INT_COLS[0]]
        for _ in range(30):
            n1 = self.rng.randint(1, 25)
            n2 = self.rng.randint(1, 25)
            rows1 = []
            rows2 = []
            total_amt = Decimal("0.00")
            total_cnt = 0
            for idx in range(n1 + n2):
                m_idx = self.rng.randint(1, 8)
                amt = Decimal(self.rng.randint(0, 50000)) / Decimal("100")
                cnt = self.rng.randint(1, 50)
                total_amt += amt
                total_cnt += cnt
                rec = {
                    "序号": str(idx),
                    "名称（姓名）": f"商户{m_idx}",
                    "统一社会信用代码（纳税人识别号）": f"TAX{m_idx:03d}",
                    core_service.INCOME_DECIMAL_COLS[0]: f"{amt:.2f}",
                    core_service.INCOME_DECIMAL_COLS[1]: "0.00",
                    core_service.INCOME_INT_COLS[0]: str(cnt),
                }
                (rows1 if idx < n1 else rows2).append(rec)
            out = core_service.merge_income_df(pd.DataFrame(rows1), pd.DataFrame(rows2), headers, log=lambda *_: None)
            got_amt = sum((Decimal(str(x)) for x in out[core_service.INCOME_DECIMAL_COLS[0]]), Decimal("0.00"))
            got_cnt = sum(int(x) for x in out[core_service.INCOME_INT_COLS[0]])
            self.assertEqual(got_amt, total_amt)
            self.assertEqual(got_cnt, total_cnt)

    def test_ptr16_dq_run_checks_single_connection_and_null_safe(self):
        """PT-R16：dq.run_checks 单次建连 + executemany；latest() 对 NULL 安全。"""
        cur = MagicMock()
        cur.fetchall.side_effect = [
            [{"o0": 10, "g0": Decimal("100.00"), "oc": 10, "gc": Decimal("100.00")}],
            [{"o": 10, "g": Decimal("100.00"), "so": 10, "po": 10, "pp": 10}],
            [{"o": 10}],
            [{"o": 10, "p": 10}],
        ]
        lock_conn = MagicMock()
        lock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"lk": 1}
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(dq, "_lock_conn", return_value=lock_conn), patch.object(dq, "_conn", return_value=conn) as mock_conn:
            res = dq.run_checks("2026-12-28")
        self.assertEqual(mock_conn.call_count, 1)
        self.assertEqual(res["passed"], 7)
        self.assertTrue(cur.executemany.called)
        with patch.object(dq, "_q", return_value=[{"check_date": "2026-12-28", "check_name": "x", "wide_value": None, "live_value": None, "diff_value": None, "ok": 1, "checked_at": "2026-12-28 02:00:00"}]):
            latest = dq.latest()
        self.assertEqual(latest["checks"][0]["wide_value"], 0.0)

    def test_ptr17_followup_1213_retry_and_channel_nat_safe(self):
        """PT-R17：followup_service 遇 1213 死锁自动重试成功；write_detail_sheets 遇 NaT 不崩溃。"""
        cur = MagicMock()
        cur.fetchone.return_value = None
        cur.execute.side_effect = [
            None,
            Exception(1213, "Deadlock"),
            None, None, None,
        ]
        conn = self._mock_conn(cur)
        with patch("core_service.get_db_connection", return_value=conn):
            out = followup_service.upsert_followup("silent_merchant", "M1", "测试", "following", "op", "note", "admin")
        self.assertEqual(out["status"], "following")
        self.assertTrue(conn.rollback.called)
        self.assertTrue(conn.commit.called)

        df = pd.DataFrame([
            {"订单编号": "1", "订单金额": 10.0, "退款金额": 0.0, "商户金额": 9.9, "平台服务费": 0.1, "订单时间": None},
            {"订单编号": "2", "订单金额": 20.0, "退款金额": 0.0, "商户金额": 19.8, "平台服务费": 0.2, "订单时间": "2026-12-01 10:00:00"},
        ])
        fake_writer = MagicMock()
        fake_writer.sheets = {}
        with patch.object(pd.DataFrame, "to_excel", return_value=None):
            channel_adapters.write_detail_sheets(fake_writer, df, "订单时间", split_by_month=True)

    def test_ptr18_scheduler_skip_lock_does_not_persist_stale_state(self):
        """PT-R18：scheduler 抢锁失败（got_db_lock=False）时不伪刷新 DB 状态或清空缓存。"""
        cur = MagicMock()
        cur.fetchone.return_value = {"lk": 0}
        lock_conn = self._mock_conn(cur)
        fn = scheduler._record("last_daily")(lambda: 99)
        with patch("core_service.get_db_connection", return_value=lock_conn), \
             patch.object(scheduler, "_persist_state") as mock_persist, \
             patch.object(stats_service, "clear_cache") as mock_clear:
            fn()
        mock_persist.assert_not_called()
        mock_clear.assert_not_called()

    def test_ptr19_channel_analytics_zero_orders_no_fake_rate(self):
        """PT-R19：orders=0 但 refund_orders>0 时不产出 300% 虚假退款率或虚假客单价。"""
        def fake_query(sql, args=None):
            if "channel IN (1, 2)" in sql:
                return [{"channel": 1, "orders": 0, "gmv": 500}]
            return [{"stat_date": date(2026, 12, 1), "orders": 0, "refund_orders": 3, "refund_amount": 300}]
        def fake_one(sql, args=None):
            return {"orders": 0, "refund_orders": 3, "refund_amount": 300, "gmv": 0}
        with patch.object(stats_service, "_query", side_effect=fake_query), \
             patch.object(stats_service, "_one", side_effect=fake_one):
            res = stats_service.get_channel_analytics(days=7)
        self.assertEqual(res["channels"][0]["aov"], 0.0)
        self.assertEqual(res["refund_trend"][0]["refund_rate"], 0.0)
