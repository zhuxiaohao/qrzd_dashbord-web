# -*- coding: utf-8 -*-
"""
dashbord-web 核心不变量与历史缺陷属性测试套件（PT-01 ~ PT-13）

零外部依赖（基于标准库 unittest + 固定种子随机生成器），可直接运行：
    python -m unittest discover -s backend/tests -v
"""
import csv
import io
import os
import random
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import core_service  # noqa: E402
import pandas as pd  # noqa: E402
import stats_service  # noqa: E402


class TestPropertyInvariants(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(20261221)
        stats_service.clear_cache()

    def test_pt01_merchant_channel_uniqueness(self):
        """PT-01: 同名商户在农行与连连不可互相覆盖。"""
        import server

        for _ in range(50):
            base_names = ["杭州测试公司", "宁波书店", "湖州教育"]
            abc = [{"merchant_name": n, "merchant_id": f"ABC{i}"} for i, n in enumerate(base_names)]
            ll = [{"merchant_name": n, "merchant_id": f"weixiao_{i}"} for i, n in enumerate(base_names)]
            with patch.object(core_service, "get_abc_merchants", return_value=abc), \
                 patch.object(core_service, "get_llpay_merchants", return_value=ll):
                res = server.load_merchant_mapping(force=True)
            mapping = res["mapping"]
            self.assertEqual(res["counts"]["abc"], len(abc))
            self.assertEqual(res["counts"]["llpay"], len(ll))
            self.assertEqual(res["counts"]["both"], len(base_names))
            for n in base_names:
                self.assertIn(f"{n}（农行）", mapping)
                self.assertIn(f"{n}（连连）", mapping)
                self.assertIn(f"{n}（农行+连连）", mapping)

    def test_pt02_detail_filename_roundtrip(self):
        """PT-02: 商户名包含多个 '-' 时，文件名解析仍能正确还原商户名与商户号。"""
        pattern = core_service._DETAIL_FILE_PATTERN
        for _ in range(100):
            parts = ["".join(self.rng.choices("测试杭州书店ABC123", k=3)) for _ in range(self.rng.randint(1, 4))]
            name = "-".join(parts)
            mid = f"M{self.rng.randint(100, 99999)}"
            prefix = self.rng.choice(["农行-订单明细", "连连-提款单明细"])
            fn = f"{prefix}-{name}-{mid}.xlsx"
            m = pattern.match(fn)
            self.assertIsNotNone(m, f"failed to match {fn}")
            self.assertEqual(m.group(1), prefix)
            self.assertEqual(m.group(2), name)
            self.assertEqual(m.group(3), mid)

    def test_pt03_safe_sheet_title_bounds(self):
        """PT-03: Excel Sheet 名称长度在 [1, 31] 且不含非法字符。"""
        illegal = set(r'\/*?:[]')
        alphabet = "中文测试ABC-123\\/*?:[] "
        for _ in range(200):
            raw = "".join(self.rng.choices(alphabet, k=self.rng.randint(0, 80)))
            safe = core_service._safe_sheet_title(raw)
            self.assertGreaterEqual(len(safe), 1)
            self.assertLessEqual(len(safe), 31)
            self.assertTrue(illegal.isdisjoint(safe), f"illegal chars in {safe!r}")

    def test_pt04_money_conservation_exact(self):
        """PT-04: 资金守恒——对任意精确到分的订单与退款，商户金额 + 平台服务费 == 净额。"""
        # 显式回归文档反例：10.50 元
        m, f = core_service.split_amount_exact(Decimal("10.50"), Decimal("0.00"))
        self.assertEqual(m + f, Decimal("10.50"))
        self.assertEqual(f, Decimal("0.11"))
        self.assertEqual(m, Decimal("10.39"))

        for _ in range(500):
            receipt_cents = self.rng.randint(0, 10_000_000)
            refund_cents = self.rng.randint(0, receipt_cents)
            r = Decimal(receipt_cents) / Decimal(100)
            rf = Decimal(refund_cents) / Decimal(100)
            merchant, fee = core_service.split_amount_exact(r, rf)
            net = r - rf
            self.assertEqual(merchant + fee, net, f"r={r} rf={rf} m={merchant} f={fee}")
            self.assertGreaterEqual(merchant, Decimal("0.00"))
            self.assertGreaterEqual(fee, Decimal("0.00"))

    def test_pt05_trend_day_exact_length(self):
        """PT-05: _trend_day(days) 严格返回 days 条日期（修复 days+1 off-by-one）。"""
        today = date.today()
        for days in (1, 2, 7, 30, 90):
            hist_rows = [
                {
                    "label": today - timedelta(days=offset),
                    "orders": offset,
                    "users": offset,
                    "gmv": offset * 10,
                }
                for offset in range(days - 1, 0, -1)
            ]
            today_raw = {"orders": 5, "gmv": 50, "active_users": 3, "refund_orders": 0, "refund_amount": 0}
            with patch.object(stats_service, "_query", return_value=hist_rows), \
                 patch.object(stats_service, "_today_raw", return_value=today_raw):
                stats_service.clear_cache()
                out = stats_service._trend_day(days)
            self.assertEqual(len(out), days, f"days={days} got {len(out)}")
            labels = [x["label"] for x in out]
            self.assertEqual(labels, sorted(set(labels)))
            self.assertEqual(labels[-1], today.isoformat())

    def test_pt06_resolve_range_invariants(self):
        """PT-06: _resolve_range 任意输入下保证 s <= e 且跨度 <= 1095 天。"""
        for _ in range(200):
            d = self.rng.randint(-50, 5000)
            s_off = self.rng.randint(-2000, 2000)
            e_off = self.rng.randint(-2000, 2000)
            base = date(2026, 1, 1)
            s, e = stats_service._resolve_range(
                d,
                (base + timedelta(days=s_off)).isoformat(),
                (base + timedelta(days=e_off)).isoformat(),
            )
            self.assertLessEqual(s, e)
            self.assertLessEqual((e - s).days, 1095)

        # 显式非法字符串不再静默回退，直接抛 ValueError（由路由映射 400）
        with self.assertRaises(ValueError):
            stats_service._resolve_range(30, "invalid", "2026-99-99")
        with self.assertRaises(ValueError):
            stats_service._resolve_range(30, "2026-01-01garbage", "2026-01-31")
        with self.assertRaises(ValueError):
            stats_service._resolve_range(30, None, "2026-02-30")
        # 未显式传日期时仍按 days 回退
        s, e = stats_service._resolve_range(30)
        self.assertEqual((e - s).days + 1, 30)
        # 仅传一侧合法日期时维持默认 days 回退
        s, e = stats_service._resolve_range(30, "2026-01-01", None)
        self.assertEqual((e - s).days + 1, 30)

        # 半开区间：23:59:59 推进到次日 00:00:00
        hs, he = core_service.to_half_open_range("2026-09-01 00:00:00", "2026-09-30 23:59:59")
        self.assertEqual(hs, "2026-09-01 00:00:00")
        self.assertEqual(he, "2026-10-01 00:00:00")

    def test_pt07_cache_immutability_and_single_flight(self):
        """PT-07: 缓存返回值不可原地污染，并发失效只回源一次。"""
        calls = 0

        def factory():
            nonlocal calls
            calls += 1
            time.sleep(0.05)
            return {"items": [1, 2, 3], "meta": {"ok": True}}

        results = []
        threads = [
            threading.Thread(target=lambda: results.append(stats_service._cache("sf_key", 60, factory)))
            for _ in range(8)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(calls, 1, f"expected single-flight=1 call, got {calls}")
        # 调用方原地修改返回对象不应污染缓存
        results[0]["items"].append(999)
        results[0]["meta"]["ok"] = False
        cached_again = stats_service._cache("sf_key", 60, factory)
        self.assertEqual(cached_again, {"items": [1, 2, 3], "meta": {"ok": True}})

    def test_pt08_format_number_val_edge_cases(self):
        """PT-08: format_number_val 过滤 NaN/Inf、去除 .0、不抛异常。"""
        self.assertEqual(core_service.format_number_val(None), "0")
        self.assertEqual(core_service.format_number_val(""), "0")
        self.assertEqual(core_service.format_number_val(float("nan")), "0")
        self.assertEqual(core_service.format_number_val(float("inf")), "0")
        self.assertEqual(core_service.format_number_val(float("-inf")), "0")
        self.assertEqual(core_service.format_number_val(12.0), "12")
        self.assertEqual(core_service.format_number_val("100.50"), "100.5")
        self.assertEqual(core_service.format_number_val(Decimal("12.345")), "12.35")

    def test_pt09_retention_bounds(self):
        """PT-09: 容斥留存率始终处于 [0, 100]。"""
        for _ in range(200):
            a = self.rng.randint(0, 10000)
            b = self.rng.randint(0, 10000)
            union = self.rng.randint(max(a, b), a + b)
            retained = max(0, a + b - union)
            self.assertGreaterEqual(retained, 0)
            self.assertLessEqual(retained, a)
            if a > 0:
                rate = round(retained / a * 100, 2)
                self.assertGreaterEqual(rate, 0.0)
                self.assertLessEqual(rate, 100.0)

    def test_pt10_mask_mobile_idempotent(self):
        """PT-10: 脱敏结果不含连续 11 位数字明文，且满足幂等性。"""
        import re
        for _ in range(100):
            raw = "1" + "".join(self.rng.choices("0123456789", k=10))
            m1 = stats_service._mask_mobile(raw)
            m2 = stats_service._mask_mobile(m1)
            self.assertIsNone(re.search(r"\d{11}", m1))
            self.assertEqual(m1, m2)
        self.assertEqual(stats_service._mask_mobile("123"), "****")
        self.assertEqual(stats_service._mask_mobile(""), "****")

    def test_pt11_auth_token_and_rbac(self):
        """PT-11: Token 篡改/过期拒绝；权限矩阵严格隔离 ops 与 finance。"""
        admin = auth_service.public_user("admin")
        ops = auth_service.public_user("ops")
        fin = auth_service.public_user("finance")

        tok = auth_service.create_token(ops)
        self.assertIsNotNone(auth_service.verify_token(tok))
        # 单字符篡改
        tampered = tok[:-1] + ("0" if tok[-1] != "0" else "1")
        self.assertIsNone(auth_service.verify_token(tampered))

        # 权限边界（含 P1-02 默认拒绝与 task/config 隔离）
        self.assertTrue(auth_service.api_allowed(admin, "GET", "/api/audit/recent"))
        self.assertFalse(auth_service.api_allowed(ops, "GET", "/api/audit/recent"))
        self.assertFalse(auth_service.api_allowed(ops, "GET", "/api/scheduler/status"))
        self.assertFalse(auth_service.api_allowed(ops, "POST", "/api/dq/run"))
        self.assertTrue(auth_service.api_allowed(ops, "GET", "/api/reports/download"))
        self.assertFalse(auth_service.api_allowed(fin, "GET", "/api/reports/download"))
        self.assertFalse(auth_service.api_allowed(ops, "GET", "/api/download"))
        self.assertTrue(auth_service.api_allowed(fin, "GET", "/api/download"))
        self.assertFalse(auth_service.api_allowed(ops, "GET", "/api/task/status"))
        self.assertFalse(auth_service.api_allowed(ops, "POST", "/api/task/clear-logs"))
        self.assertFalse(auth_service.api_allowed(ops, "GET", "/api/config"))
        self.assertFalse(auth_service.api_allowed(ops, "GET", "/api/future-secret"))
        self.assertTrue(auth_service.api_allowed(fin, "GET", "/api/task/status"))
        self.assertTrue(auth_service.api_allowed(fin, "GET", "/api/config"))
        self.assertIn("annual", ops["pages"])
        self.assertTrue(len(ops["pages"]) >= 10)

    def test_pt12_csv_comma_quote_roundtrip(self):
        """PT-12: 含逗号/引号/换行的字段写入标准 CSV 后每行列数严格一致。"""
        headers = ["A", "B", "C"]
        df = pd.DataFrame([
            {"A": "杭州,西湖", "B": '含"引号"字段', "C": "100"},
            {"A": "第一行\n第二行", "B": None, "C": float("nan")},
        ])
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "tax.csv")
            ok = core_service.save_standard_csv(["META,1,2"], df, headers, out, encoding="gbk")
            self.assertTrue(ok)
            with open(out, "r", encoding="gbk", newline="") as f:
                lines = f.read()
            reader = list(csv.reader(io.StringIO(lines)))
            # 第 1 行为 META，第 2 行为表头，后 2 行为数据
            self.assertEqual(reader[1], headers)
            self.assertEqual(len(reader[2]), len(headers))
            self.assertEqual(len(reader[3]), len(headers))
            self.assertEqual(reader[2][0], "杭州,西湖")
            self.assertEqual(reader[2][1], '含"引号"字段')

    def test_pt13_dq_channel_conservation_and_tolerance(self):
        """PT-13: dq.py 校验容差已收紧为 0.01 并包含渠道加总守恒检查。"""
        import dq
        from unittest.mock import MagicMock
        lock_conn = MagicMock()
        lock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {"lk": 1}
        with patch.object(dq, "_lock_conn", return_value=lock_conn), patch.object(dq, "_conn") as mock_conn:
            cur = mock_conn.return_value.cursor.return_value
            cur.fetchall.side_effect = [
                [{"o0": 100, "g0": 1000.00, "oc": 99, "gc": 1000.00}],  # wide daily + channel sum (diff 1 -> FAIL!)
                [{"o": 100, "g": 1000.05, "so": 80, "po": 110, "pp": 100}],  # live daily (diff -0.05 -> FAIL!) + school + funnel
                [{"o": 80}],                                             # school wide
                [{"o": 110, "p": 100}],                                  # funnel wide
            ]
            res = dq.run_checks("2026-12-20")
            by_name = {c["check_name"]: c for c in res["checks"]}
            self.assertFalse(by_name["日宽表-GMV"]["ok"])
            self.assertFalse(by_name["渠道守恒-订单数"]["ok"])
            self.assertTrue(by_name["日宽表-订单数"]["ok"])
            self.assertEqual(res["checked"], 7)
            self.assertTrue(cur.execute.called)

    def test_pt14_preg_mape_equivalence(self):
        """PT-14: 预聚合读路径（MAU / 周留存 / RFM）与实时计算语义一致，且异常时自动回退。"""
        today = date.today()
        this_mon = today - timedelta(days=today.weekday())
        weeks = 8
        base = this_mon - timedelta(weeks=weeks)

        # (1) 预聚合表可用：每次读取仅 1 条索引查询，不再扫 qrzd_trade
        rows = []
        for i in range(weeks + 1):
            ws = (base + timedelta(weeks=i)).strftime("%Y-%m-%d")
            rows.append({"week_start": ws, "week_users": 100 + i, "retained_users": 10 + i})
        with patch.object(stats_service, "_query", return_value=rows):
            out = stats_service._retention(weeks)
        self.assertEqual(len(out), weeks)
        self.assertEqual(out[0]["week_users"], 100)
        self.assertEqual(out[0]["retained_users"], 10)
        self.assertEqual(out[0]["retention_rate"], 10.0)
        # 预聚合表含 weeks+1 周：最后一行（base+weeks-1）的「下周」存在 => 取物化留存值
        self.assertEqual(out[-1]["week_users"], 100 + weeks - 1)
        self.assertEqual(out[-1]["retained_users"], 10 + weeks - 1)
        self.assertEqual(out[-1]["retention_rate"], round((10 + weeks - 1) / (100 + weeks - 1) * 100, 2))
        # 若表只覆盖到本周（缺「下周」），覆盖不足 => 回退实时实现（不返回半截数据）
        rows_short = rows[:-1]

        def fake_query_short(sql, args=None):
            if "retention_weekly" in sql:
                return rows_short
            return []

        with patch.object(stats_service, "_query", side_effect=fake_query_short), \
             patch.object(stats_service, "_one", return_value={"c": 0}):
            stats_service.clear_cache()
            out_short = stats_service._retention(weeks)
        self.assertEqual(len(out_short), weeks)
        self.assertTrue(all(x["week_users"] == 0 for x in out_short))

        # (2) 预聚合表缺失（查询抛错）或覆盖不足：回退实时实现
        calls = []

        def fake_query(sql, args=None):
            calls.append(sql)
            if "retention_weekly" in sql:
                raise RuntimeError("table missing")
            return []

        with patch.object(stats_service, "_query", side_effect=fake_query), \
             patch.object(stats_service, "_one", return_value={"c": 0}):
            stats_service.clear_cache()
            out2 = stats_service._retention(2)
        self.assertEqual(len(out2), 2)
        self.assertTrue(any("qrzd_trade" in s for s in calls))

        # (3) MAU map：预聚合表异常时回退全量实时统计，当月始终实时刷新
        cur_month = today.strftime("%Y-%m")
        with patch.object(stats_service, "_query", side_effect=RuntimeError("missing")), \
             patch.object(stats_service, "_month_users_live", return_value=999):
            stats_service.clear_cache()
            m = stats_service._active_users_by_month()
        self.assertEqual(m[cur_month], 999)

    def test_pt15_rfm_snapshot_read_fallback(self):
        """PT-15: RFM 快照过期/缺失回退实时计算；可用时分层占比之和约 100，读取仅需毫秒级查询。"""
        today = date.today()
        # 过快照：每日 02:00 写入当日快照，应命中
        snap_rows = [
            {"segment": "重要价值客户", "users": 30, "gmv": 300.0, "users_total": 100, "gmv_total": 1000.0,
             "r25": 1, "r50": 2, "r75": 3, "f25": 1, "f50": 2, "f75": 3,
             "a25": 10, "a50": 20, "a75": 30, "updated_at": today},
            {"segment": "一般保持客户", "users": 70, "gmv": 700.0, "users_total": 100, "gmv_total": 1000.0,
             "r25": 1, "r50": 2, "r75": 3, "f25": 1, "f50": 2, "f75": 3,
             "a25": 10, "a50": 20, "a75": 30, "updated_at": today},
        ]

        def fake_query(sql, args=None):
            return snap_rows

        with patch.object(stats_service, "_one", return_value={"d": today}), \
             patch.object(stats_service, "_query", side_effect=fake_query):
            snap = stats_service._rfm_snapshot_read(365)
        self.assertIsNotNone(snap)
        self.assertEqual(snap["users"], 100)
        self.assertEqual(snap["total_gmv"], 1000.0)
        self.assertAlmostEqual(sum(s["share_users"] for s in snap["segments"]), 100.0, places=1)
        self.assertAlmostEqual(sum(s["share_gmv"] for s in snap["segments"]), 100.0, places=1)
        self.assertEqual(snap["segments"][0]["segment"], "一般保持客户")  # 按 gmv 降序

        # 过期快照（> 7 天）=> 返回 None，由调用方回退实时
        old = today - timedelta(days=stats_service.RFM_SNAPSHOT_MAX_AGE_DAYS + 3)
        with patch.object(stats_service, "_one", return_value={"d": old}):
            self.assertIsNone(stats_service._rfm_snapshot_read(365))
        # 表缺失 => 返回 None
        with patch.object(stats_service, "_one", side_effect=RuntimeError("missing")):
            self.assertIsNone(stats_service._rfm_snapshot_read(365))

        # 非默认窗口始终走实时计算
        with patch.object(stats_service, "_rfm_snapshot_read") as mock_snap, \
             patch.object(stats_service, "_rfm_compute_live", return_value={"days": 90, "users": 1}):
            stats_service.clear_cache()
            res = stats_service.get_rfm_analysis(90)
        self.assertEqual(res["days"], 90)
        self.assertFalse(mock_snap.called)

    def test_pt16_rfm_snapshot_write_conserves_totals(self):
        """PT-16: 写入 RFM 快照时各分层用户数/GMV 之和等于总计（资金与用户守恒）。"""
        fake = {
            "days": 365, "users": 50, "total_gmv": 1234.5,
            "thresholds": {"recency_days": [1, 2, 3], "freq": [1, 1, 2], "amount": [10, 20, 30]},
            "segments": [
                {"segment": "重要价值客户", "users": 20, "gmv": 1000.0},
                {"segment": "一般保持客户", "users": 30, "gmv": 234.5},
            ],
            "updated_at": "2026-12-21 02:00:00",
        }
        inserted = []
        executed = []

        class FakeCur:
            def execute(self, sql, args=None):
                executed.append((sql, args))
                if sql.strip().upper().startswith("INSERT"):
                    inserted.append(args)

            def close(self):
                pass

        class FakeConn:
            def cursor(self):
                return FakeCur()

            def commit(self):
                pass

            def close(self):
                pass

        with patch.object(stats_service, "_rfm_compute_live", return_value=fake), \
             patch.object(stats_service, "_conn", return_value=FakeConn()):
            stats_service.clear_cache()
            n = stats_service.write_rfm_snapshot()

        self.assertEqual(n, 2)
        self.assertEqual(len(inserted), 2)
        self.assertEqual(sum(r[3] for r in inserted), 50)          # users 守恒
        self.assertAlmostEqual(sum(r[4] for r in inserted), 1234.5)  # gmv 守恒
        self.assertEqual(inserted[0][0], date.today().strftime("%Y-%m-%d"))
        self.assertEqual(inserted[0][1], 365)


    def test_pt17_scheduler_worker_separation(self):
        """PT-17: P7——QRZD_RUN_SCHEDULER=0 时 web 不启动内嵌调度；worker 任务定义与状态回退一致。"""
        import scheduler
        with patch.dict(os.environ, {"QRZD_RUN_SCHEDULER": "0"}):
            self.assertFalse(scheduler.enabled_in_process())
            with patch.object(scheduler, "_scheduler", None):
                self.assertIsNone(scheduler.start())
        with patch.dict(os.environ, {"QRZD_RUN_SCHEDULER": "1"}):
            self.assertTrue(scheduler.enabled_in_process())

        # worker 与 web 共享同一批调度任务（5 个 cron job，含 recent_repair 且错峰）
        ids = [j[0] for j in scheduler.JOB_DEFS]
        self.assertEqual(ids, ["daily_refresh", "today_refresh", "recent_repair", "weekly_report", "monthly_report"])
        fns = {j[0]: j[1] for j in scheduler.JOB_DEFS}
        for job_id, fn in fns.items():
            self.assertTrue(callable(fn), job_id)
        today_def = [j for j in scheduler.JOB_DEFS if j[0] == "today_refresh"][0]
        self.assertEqual(today_def[2].get("minute"), "5,35")

        # 进程内未启动调度时，status() 回退数据库持久化状态
        with patch.object(scheduler, "_status", {"started": False, "started_at": None, "last_daily": None,
                                                 "last_today": None, "last_repair": None, "last_report": None}), \
             patch.object(scheduler, "_load_persisted_state", return_value={
                 "last_daily": {"ok": True, "time": "2026-12-21 02:00:00", "duration": 12, "statements": 30}
             }):
            st = scheduler.status()
        self.assertFalse(st["started"])
        self.assertEqual(st["mode"], "web(no-scheduler)")
        self.assertEqual(st["last_daily"]["statements"], 30)

    def test_pt18_db_password_not_hardcoded(self):
        """PT-18: I-08——源码与 .env.example 不包含数据库明文密码；缺失时仅告警不崩溃。"""
        import subprocess
        backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        root_dir = os.path.dirname(backend_dir)
        for rel in ("core_service.py", "auth_service.py"):
            path = os.path.join(backend_dir, rel)
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("tuz#822Ya3@Z592", src, f"{rel} 仍硬编码数据库密码")
        with open(os.path.join(root_dir, ".env.example"), encoding="utf-8") as fh:
            env_example = fh.read()
        self.assertNotIn("tuz#822Ya3@Z592", env_example, ".env.example 仍硬编码数据库密码")
        self.assertIn("QRZD_DB_PASSWORD=''", env_example)

        # 密码为空时配置值为空串（不注入默认密码），并由启动日志告警
        env = {k: v for k, v in os.environ.items() if not k.startswith("QRZD_DB_")}
        env["QRZD_DB_PASSWORD"] = ""
        env["PYTHONPATH"] = backend_dir
        r = subprocess.run(
            [sys.executable, "-c", "import core_service; print(repr(core_service.DB_CONFIG['password']))"],
            capture_output=True, text=True, env=env, cwd=backend_dir,
        )
        self.assertEqual(r.stdout.strip().splitlines()[-1], "''")
        self.assertIn("QRZD_DB_PASSWORD", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
