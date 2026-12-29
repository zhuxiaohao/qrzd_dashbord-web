"""e33ff765 第五轮深度细节打磨回归测试（T02 / T03 / T09）。"""
import importlib
import io
import os
import queue
import sys
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import core_service  # noqa: E402
import export_service  # noqa: E402
import server  # noqa: E402
import stats_service  # noqa: E402


class TestPolishE33ff765(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)
        cls.admin_user = auth_service.public_user("admin")
        cls.admin_token = auth_service.create_token(cls.admin_user)
        cls.headers = {"Authorization": f"Bearer {cls.admin_token}"}

    def test_client_ip_trusted_proxies_and_xff_right_to_left(self):
        def make_req(host, headers):
            return SimpleNamespace(
                client=SimpleNamespace(host=host),
                headers={k.lower(): v for k, v in headers.items()},
            )

        with patch.dict(os.environ, {"QRZD_TRUSTED_PROXIES": "127.0.0.1/32,10.0.0.1/32"}):
            # 非受信私网 IP 伪造头必须被忽略
            req_untrusted = make_req("10.0.0.8", {"X-Real-IP": "1.2.3.4", "X-Forwarded-For": "5.6.7.8"})
            self.assertEqual(server._client_ip(req_untrusted), "10.0.0.8")
            # 受信代理多跳 XFF：从右向左跳过受信代理取首个非受信合法 IP
            req_xff = make_req("127.0.0.1", {"X-Forwarded-For": "9.9.9.9, 203.0.113.5, 10.0.0.1"})
            self.assertEqual(server._client_ip(req_xff), "203.0.113.5")
            # 非法 XFF/X-Real-IP 回退直连 IP
            req_bad = make_req("127.0.0.1", {"X-Forwarded-For": "not-an-ip", "X-Real-IP": "also-bad"})
            self.assertEqual(server._client_ip(req_bad), "127.0.0.1")

    def test_authenticate_detail_unknown_user_still_runs_verify_password(self):
        with patch.object(auth_service, "_get_cached_user_row", return_value=(None, None)), \
             patch.object(auth_service, "_remember_user_row"), \
             patch.object(auth_service, "verify_password", return_value=False) as mock_verify:
            user, reason = auth_service.authenticate_detail("no_such_user_xyz", "SomePass123!")
        self.assertIsNone(user)
        self.assertEqual(reason, auth_service.AUTH_INVALID)
        mock_verify.assert_called_once()

    def test_prod_low_entropy_token_secret_rejected(self):
        orig_mod = sys.modules.pop("auth_service", None)
        try:
            with patch.dict(os.environ, {"QRZD_ENV": "prod", "QRZD_TOKEN_SECRET": "a" * 32}):
                with self.assertRaises(RuntimeError):
                    importlib.import_module("auth_service")
        finally:
            if orig_mod is not None:
                sys.modules["auth_service"] = orig_mod

    def test_snapshot_and_package_skip_external_symlinks(self):
        with tempfile.TemporaryDirectory() as base, tempfile.TemporaryDirectory() as outside:
            ext_file = os.path.join(outside, "secret.txt")
            with open(ext_file, "w", encoding="utf-8") as fh:
                fh.write("secret")
            normal_file = os.path.join(base, "ok.csv")
            with open(normal_file, "w", encoding="utf-8") as fh:
                fh.write("ok")
            link_path = os.path.join(base, "escape.txt")
            symlink_created = False
            try:
                os.symlink(ext_file, link_path)
                symlink_created = True
            except (OSError, NotImplementedError):
                pass

            if symlink_created:
                snap = server._snapshot_output_files(base)
                self.assertIn("ok.csv", snap)
                self.assertNotIn("escape.txt", snap)
                info = server.package_task_outputs("tax", base, {})
                self.assertIsNotNone(info)
                with zipfile.ZipFile(os.path.join(base, *info["rel_path"].split("/"))) as zf:
                    self.assertEqual(zf.namelist(), ["ok.csv"])
            else:
                # Windows 非提权环境无法创建软链时，校验 islink 分支被显式调用拦截
                with patch.object(server.os.path, "islink", side_effect=lambda p: p.endswith("ok.csv")):
                    snap = server._snapshot_output_files(base)
                    self.assertNotIn("ok.csv", snap)

    def test_api_refresh_returns_non_null_user_without_second_verify(self):
        new_tok = auth_service.create_token(self.admin_user)
        with patch.object(auth_service, "refresh_token_with_user", return_value=(new_tok, self.admin_user, auth_service.AUTH_OK)), \
             patch.object(auth_service, "verify_token", return_value=None) as mock_verify:
            resp = self.client.post("/api/auth/refresh", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["ok"])
        self.assertIsNotNone(body["user"])
        self.assertEqual(body["user"]["username"], "admin")
        mock_verify.assert_not_called()

    def test_enum_query_params_reject_overlong_values(self):
        long_val = "x" * 33
        r1 = self.client.get(f"/api/stats/merchants?channel={long_val}", headers=self.headers)
        r2 = self.client.get(f"/api/stats/silent-merchants?level={long_val}", headers=self.headers)
        r3 = self.client.get(f"/api/analytics/user/frequency?scope={long_val}", headers=self.headers)
        r4 = self.client.get(f"/api/analytics/product/rank?dim={long_val}", headers=self.headers)
        for idx, resp in enumerate((r1, r2, r3, r4), 1):
            self.assertEqual(resp.status_code, 422, msg=f"case {idx} got {resp.status_code}")

    def test_merge_merchant_channel_excels_skips_empty_workbook(self):
        with tempfile.TemporaryDirectory() as tmp:
            abc_path = os.path.join(tmp, "农行-订单明细-测试商户-M1.xlsx")
            ll_path = os.path.join(tmp, "连连-提款单明细-测试商户-M1.xlsx")
            # 仅含空「月度汇总」工作表，合并后 out_wb.sheetnames 为空
            for p in (abc_path, ll_path):
                wb = Workbook()
                wb.active.title = "月度汇总"
                wb.save(p)
                wb.close()
            merged = core_service.merge_merchant_channel_excels(
                generated_files=[abc_path, ll_path],
                output_dir=tmp,
            )
            self.assertEqual(merged, [])
            part_files = [
                f for _r, _d, fs in os.walk(tmp) for f in fs if f.endswith(".part.xlsx")
            ]
            self.assertEqual(part_files, [])

    def test_export_finance_fixed_merchants_uses_exact_match(self):
        sample_merchants = [
            {"merchant_name": "甲商户", "abc_id": "A0", "llpay_id": ""},
            {"merchant_name": "甲商户科技", "abc_id": "A1", "llpay_id": ""},
        ]
        logs = []
        fake_conn = MagicMock()
        fake_conn.cursor.side_effect = RuntimeError("STOP_AFTER_TARGET")
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(core_service, "FINANCE_FIXED_MERCHANTS", sample_merchants), \
             patch.object(core_service, "get_db_connection", return_value=fake_conn):
            with self.assertRaisesRegex(RuntimeError, "STOP_AFTER_TARGET"):
                core_service.export_finance_fixed_merchants(
                    start_date="2026-12-01",
                    end_date="2026-12-02",
                    output_dir=tmp,
                    selected_merchant_name="甲商户科技",
                    log=lambda m, *_a: logs.append(str(m)),
                )
        joined = "\n".join(logs)
        self.assertIn("待处理财务指定商户: 1 家（甲商户科技）", joined)
        self.assertNotIn("甲商户,", joined)
        fake_conn.close.assert_called_once()

    def test_close_all_pools_closes_idle_connections_and_clears_dict(self):
        fake_conn = MagicMock()
        q = queue.Queue()
        q.put((fake_conn, 0.0))
        with core_service._POOL_LOCK:
            orig_pools = dict(core_service._POOLS)
            orig_sems = dict(core_service._POOL_SEMS)
            core_service._POOLS.clear()
            core_service._POOL_SEMS.clear()
            core_service._POOLS["k"] = q
        try:
            core_service.close_all_pools()
            fake_conn.close.assert_called_once()
            self.assertEqual(len(core_service._POOLS), 0)
            self.assertEqual(len(core_service._POOL_SEMS), 0)
        finally:
            with core_service._POOL_LOCK:
                core_service._POOLS.update(orig_pools)
                core_service._POOL_SEMS.update(orig_sems)

    def test_export_copy_terms_user_and_subscription(self):
        fake_user = {
            "summary": {
                "total_users": 100, "period_users": 20, "new_users": 10,
                "old_users": 10, "repeat_users": 3, "repurchase_rate": 15.0,
                "orders": 25, "gmv": 2500.0, "orders_per_user": 1.25, "avg_order_value": 100.0,
            },
            "compare": {},
            "new_user_trend": [],
            "semester_retention": [],
        }
        fake_freq = {"buckets": []}
        with patch.object(stats_service, "get_user_analytics", return_value=fake_user), \
             patch.object(stats_service, "get_user_order_frequency", return_value=fake_freq):
            buf_u, _ = export_service._build_user(365)
        wb_u = load_workbook(io.BytesIO(buf_u))
        metrics = [r[0] for r in wb_u["用户概览"].iter_rows(values_only=True)]
        self.assertIn("周期内多单用户数", metrics)
        ret_hdr = list(wb_u["跨学期留存率"].iter_rows(values_only=True))[0]
        self.assertIn("上学期留存用户数", ret_hdr)

        fake_sub = {
            "period": {"days": 365, "start": "2026-01-01", "end": "2026-12-31"},
            "window_days": 90,
            "summary": {
                "expired_users": 10, "renewed_users": 5, "renewal_rate": 50.0,
                "mature_expired_users": 8, "mature_renewed_users": 4, "mature_renewal_rate": 50.0,
            },
            "monthly": [],
            "by_grade": [],
            "by_school": [],
            "timing": [],
        }
        with patch.object(stats_service, "get_subscription_analytics", return_value=fake_sub):
            buf_s, _ = export_service._build_subscription(365)
        wb_s = load_workbook(io.BytesIO(buf_s))
        sub_metrics = [r[0] for r in wb_s["续订汇总"].iter_rows(values_only=True)]
        self.assertIn("观察期已满的期满用户数", sub_metrics)


if __name__ == "__main__":
    unittest.main()
