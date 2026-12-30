# -*- coding: utf-8 -*-
"""组织渠道资金对账中心（纯只读）回归单元测试。"""
import io
import os
import sys
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import export_service  # noqa: E402
import reconciliation_service  # noqa: E402
import server  # noqa: E402


def _make_conn_with_results(result_sets):
    """按 execute 顺序依次返回 fetchall 结果集的假数据库连接。"""
    executed_sqls = []
    executed_params = []
    idx = {"i": 0}
    cur = MagicMock()
    cur.__enter__.return_value = cur

    def _exec(sql, params=None):
        executed_sqls.append(sql)
        executed_params.append(params)

    def _fetchall():
        i = idx["i"]
        idx["i"] += 1
        return result_sets[i] if i < len(result_sets) else []

    cur.execute.side_effect = _exec
    cur.fetchall.side_effect = _fetchall
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, executed_sqls, executed_params


class TestReconciliation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def setUp(self):
        reconciliation_service.clear_cache()
        test_helpers.install_test_local_users()
        self.admin_h = {"Authorization": f"Bearer {auth_service.create_token(auth_service.public_user('admin'))}"}
        dash_user = {
            "id": 99,
            "username": "dash_only",
            "display": "看板访客",
            "is_superadmin": False,
            "role": "user",
            "pages": ["dashboard"],
            "pw_fp": "test",
        }
        self.dash_user = dash_user

    def test_mask_bank_account(self):
        self.assertEqual(reconciliation_service.mask_bank_account("6222021234567891024"), "6222 **** **** 1024")
        self.assertEqual(reconciliation_service.mask_bank_account("3301 0000 8899"), "3301 **** **** 8899")
        self.assertEqual(reconciliation_service.mask_bank_account("12345678"), "****")
        self.assertEqual(reconciliation_service.mask_bank_account(""), "")
        self.assertEqual(reconciliation_service.mask_bank_account(None), "")

    def test_overview_identity_union_and_status_thresholds(self):
        orders = [
            # 1) 农行新版：有订单 + 有在途(7) + 有已提款
            {
                "group_id": 10, "is_new_divide": 1, "group_name": "甲组织",
                "order_count": 10, "gross_gmv": Decimal("1000.00"), "refund_total": Decimal("100.00"),
                "platform_fee": Decimal("9.00"), "net_receivable": Decimal("891.00"),
                "guaranteed_receivable": Decimal("800.00"),
            },
            # 2) 连连：仅有未提款订单（模拟 merchant_no 为空），应完整保留
            {
                "group_id": 20, "is_new_divide": 2, "group_name": "乙组织",
                "order_count": 5, "gross_gmv": Decimal("500.00"), "refund_total": Decimal("0.00"),
                "platform_fee": Decimal("5.00"), "net_receivable": Decimal("495.00"),
                "guaranteed_receivable": Decimal("495.00"),
            },
            # 3) 连连：有 0.01 元舍入差，不应误报 diff
            {
                "group_id": 30, "is_new_divide": 2, "group_name": "丙组织",
                "order_count": 1, "gross_gmv": Decimal("100.00"), "refund_total": Decimal("0.00"),
                "platform_fee": Decimal("1.00"), "net_receivable": Decimal("99.00"),
                "guaranteed_receivable": Decimal("99.00"),
            },
            # 4) 连连：实付差额 >= 0.02，应标记 diff
            {
                "group_id": 40, "is_new_divide": 2, "group_name": "丁组织",
                "order_count": 2, "gross_gmv": Decimal("200.00"), "refund_total": Decimal("0.00"),
                "platform_fee": Decimal("2.00"), "net_receivable": Decimal("198.00"),
                "guaranteed_receivable": Decimal("198.00"),
            },
        ]
        wd_abc = [
            {
                "group_id": 10, "group_name": "甲组织", "wd_group_name": "甲组织",
                "paid_amount": Decimal("500.00"), "frozen_amount": Decimal("100.00"),
                "pending_count": 1, "paid_count": 2,
            },
            # 仅有提款单无订单的组织（并集必须保留，且负余额触发 diff）
            {
                "group_id": 50, "group_name": "", "wd_group_name": "戊组织",
                "paid_amount": Decimal("50.00"), "frozen_amount": Decimal("0.00"),
                "pending_count": 0, "paid_count": 1,
            },
        ]
        wd_llpay = [
            {
                "group_id": 30, "group_name": "丙组织", "wd_group_name": "丙组织",
                "paid_amount": Decimal("98.99"), "applied_paid_amount": Decimal("99.00"),
                "reply_diff": Decimal("0.01"), "llpay_fee_total": Decimal("0.50"),
                "frozen_amount": Decimal("0.00"), "pending_count": 0, "paid_count": 1,
            },
            {
                "group_id": 40, "group_name": "丁组织", "wd_group_name": "丁组织",
                "paid_amount": Decimal("190.00"), "applied_paid_amount": Decimal("195.00"),
                "reply_diff": Decimal("5.00"), "llpay_fee_total": Decimal("1.00"),
                "frozen_amount": Decimal("0.00"), "pending_count": 0, "paid_count": 1,
            },
        ]
        conn, sqls, _ = _make_conn_with_results([orders, wd_abc, wd_llpay, [], [], []])
        with patch.object(reconciliation_service.core_service, "get_db_connection", return_value=conn):
            res = reconciliation_service.get_overview()

        # SQL 必须限定分账口径并排除旧版农行(0)
        self.assertIn("is_new_divide IN (1, 2)", sqls[0])
        self.assertIn("is_new_divide = 1", sqls[1])
        self.assertIn("reply_draw_money", sqls[2])
        self.assertIn("draw_status IN (1, 2, 7, 8, 9, 10)", sqls[1])
        self.assertIn("draw_status IN (1, 2, 7, 8, 9, 10)", sqls[2])
        self.assertNotIn("qrzd_trade_divide", sqls[0])

        by_key = {(r["group_id"], r["channel"]): r for r in res["items"]}
        self.assertEqual(len(by_key), 5)
        self.assertEqual(by_key[(10, "abc")]["available_balance"], 291.0)
        self.assertEqual(by_key[(10, "abc")]["status"], "pending")
        self.assertEqual(by_key[(20, "llpay")]["available_balance"], 495.0)
        self.assertEqual(by_key[(20, "llpay")]["status"], "balanced")
        self.assertEqual(by_key[(30, "llpay")]["status"], "balanced")  # 0.01 舍入差不误报
        self.assertEqual(by_key[(40, "llpay")]["status"], "diff")
        self.assertEqual(by_key[(40, "llpay")]["diff_amount"], 5.0)
        self.assertEqual(by_key[(50, "abc")]["group_name"], "戊组织")
        self.assertEqual(by_key[(50, "abc")]["status"], "diff")
        self.assertEqual(by_key[(50, "abc")]["available_balance"], -50.0)
        self.assertEqual(res["kpi"]["diff_group_count"], 2)
        self.assertEqual(res["kpi"]["total_receivable"], 1683.0)
        self.assertEqual(res["kpi"]["total_paid"], 838.99)
        self.assertEqual(res["kpi"]["total_frozen"], 100.0)

    def test_list_withdrawals_merges_status_and_masks_account(self):
        abc_rows = [
            {
                "id": 1, "withdraw_no": "A1", "created_at": "2026-12-20 10:00:00", "updated_at": "2026-12-20 10:00:00",
                "group_id": 10, "group_name": "甲组织", "merchant_no": "M_ABC", "account": "622202111122223333",
                "account_name": "甲", "bank_name": "农行", "draw_money": Decimal("100.00"), "actual_amount": Decimal("100.00"),
                "fee_amount": Decimal("0"), "is_transfer": 0, "order_no": "ORD1", "draw_status": 8,
                "refuse_reason": "", "fail_reason": "",
            },
            {
                "id": 2, "withdraw_no": "A2", "created_at": "2026-12-19 10:00:00", "updated_at": "2026-12-19 10:00:00",
                "group_id": 10, "group_name": "甲组织", "merchant_no": "M_ABC", "account": "622202111122223333",
                "account_name": "甲", "bank_name": "农行", "draw_money": Decimal("50.00"), "actual_amount": Decimal("50.00"),
                "fee_amount": Decimal("0"), "is_transfer": 0, "order_no": "", "draw_status": 4,
                "refuse_reason": "资料不齐", "fail_reason": "",
            },
        ]
        llpay_rows = [
            {
                "id": 3, "withdraw_no": "L1", "created_at": "2026-12-21 10:00:00", "updated_at": "2026-12-21 12:00:00",
                "group_id": 20, "group_name": "乙组织", "merchant_no": "weixiao_8", "account": "621483000011119999",
                "account_name": "乙", "bank_name": "招行", "draw_money": Decimal("200.00"), "actual_amount": Decimal("198.00"),
                "fee_amount": Decimal("1.50"), "is_transfer": 1, "order_no": "LL1", "draw_status": 3,
                "refuse_reason": "", "fail_reason": "",
            },
        ]
        conn, sqls, _ = _make_conn_with_results([abc_rows, llpay_rows])
        with patch.object(reconciliation_service.core_service, "get_db_connection", return_value=conn):
            res = reconciliation_service.list_withdrawals(channel="all", status="all")

        self.assertEqual(res["total"], 3)
        self.assertEqual([r["withdraw_no"] for r in res["items"]], ["L1", "A1", "A2"])
        # 连连 L1: 已打款、实付 198、差额 2、脱敏账号
        l1 = res["items"][0]
        self.assertEqual(l1["status"], "paid")
        self.assertEqual(l1["actual_amount"], 198.0)
        self.assertEqual(l1["reply_diff"], 2.0)
        self.assertEqual(l1["account_mask"], "6214 **** **** 9999")
        # 农行 A1: draw_status=8 (内部记账中) 必须归入 processing（冻结）
        a1 = res["items"][1]
        self.assertEqual(a1["status"], "processing")
        self.assertEqual(a1["raw_status_label"], "内部记账中")
        # 农行 A2: draw_status=4 (已拒绝) 归入 closed
        a2 = res["items"][2]
        self.assertEqual(a2["status"], "closed")
        self.assertEqual(a2["reason"], "资料不齐")
        self.assertIn("IFNULL(wd.reply_draw_money, wd.draw_money)", sqls[1])

    def test_validation_and_rbac_403_and_overlong_query(self):
        with self.assertRaises(ValueError):
            reconciliation_service.get_overview(channel="unknown")
        with self.assertRaises(ValueError):
            reconciliation_service.get_overview(status="bad")
        with self.assertRaises(ValueError):
            reconciliation_service.get_overview(sort_by="sql_inject")
        with self.assertRaises(ValueError):
            reconciliation_service.list_withdrawals(start="2026-12-01")  # 半开区间拒绝

        r_bad_ch = self.client.get("/api/reconciliation/overview?channel=invalid", headers=self.admin_h)
        self.assertEqual(r_bad_ch.status_code, 400)
        r_long_q = self.client.get(f"/api/reconciliation/overview?q={'a' * 101}", headers=self.admin_h)
        self.assertEqual(r_long_q.status_code, 422)

        with patch.object(auth_service, "verify_token_with_exp", return_value=(self.dash_user, 9999999999)):
            r1 = self.client.get("/api/reconciliation/overview", headers={"Authorization": "Bearer dummy"})
            r2 = self.client.get("/api/export/reconciliation", headers={"Authorization": "Bearer dummy"})
            self.assertEqual(r1.status_code, 403)
            self.assertEqual(r2.status_code, 403)

    def test_export_alias_and_formula_injection_sanitized(self):
        fake_overview = {
            "as_of": "2026-12-30 11:00:00",
            "scope_label": "全量累计（分账口径：农行新版 + 连连）",
            "total_rows": 1,
            "kpi": {
                "total_orders": 1, "total_receivable": 99.0, "total_guaranteed": 99.0,
                "total_paid": 0.0, "payout_rate": 0.0, "total_available": 99.0,
                "total_frozen": 0.0, "frozen_count": 0, "diff_group_count": 0, "diff_total_amount": 0.0,
            },
            "items": [{
                "group_id": 1, "group_name": "=CMD|' /C calc'!A0", "channel_label": "连连支付",
                "order_count": 1, "gross_gmv": 100.0, "refund_total": 0.0, "platform_fee": 1.0,
                "net_receivable": 99.0, "guaranteed_receivable": 99.0, "paid_amount": 0.0,
                "frozen_amount": 0.0, "available_balance": 99.0, "payout_rate": 0.0,
                "diff_amount": 0.0, "status_label": "账实平账", "diff_reason": "",
            }],
        }
        with patch.object(reconciliation_service, "get_overview", return_value=fake_overview):
            buf, fname = export_service.build_export("reconciliation")
        self.assertTrue(fname.endswith(".xlsx"))
        wb = load_workbook(io.BytesIO(buf))
        cell_val = wb["组织渠道资金台账"].cell(row=2, column=2).value
        self.assertTrue(str(cell_val).startswith("'="), msg=f"got {cell_val!r}")

        with patch.object(reconciliation_service, "list_withdrawals_all", return_value=([], False)):
            buf2, fname2 = export_service.build_export("reconciliation-withdrawals")
        self.assertTrue(fname2.endswith(".xlsx"))
        wb2 = load_workbook(io.BytesIO(buf2))
        self.assertIn("提款记录明细", wb2.sheetnames)


if __name__ == "__main__":
    unittest.main()
