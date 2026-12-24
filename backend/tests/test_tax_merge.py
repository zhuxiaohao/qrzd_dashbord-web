# -*- coding: utf-8 -*-
"""P0-01 单元测试：税局收入报送表跨渠道合并必须精确累加并校验金额守恒。"""
import os
import sys
import unittest
from decimal import Decimal

import pandas as pd

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import core_service  # noqa: E402


class TestTaxMerge(unittest.TestCase):
    def test_dual_channel_income_sums_precisely(self):
        c_inc = "已取得登记证照的平台内经营者收入信息-销售货物取得的收入：收入总额（元）"
        c_ref = "已取得登记证照的平台内经营者收入信息-销售货物取得的收入：退款金额（元）"
        c_comm = "支付给平台的佣金、服务费合计金额（元）*"
        c_cnt = "交易（订单）数量（笔）*"

        def make_row(name, tax_id, shop_id, inc, ref, comm, cnt):
            r = {h: "" for h in core_service.INC_HEADERS}
            r["序号"] = "1"
            r["是否已取得登记证照*"] = "Y"
            r["名称（姓名）"] = name
            r["统一社会信用代码（纳税人识别号）"] = tax_id
            r["收入来源的店铺（用户）名称*"] = name
            r["收入来源的店铺（用户）唯一标识码*"] = shop_id
            r[c_inc] = str(inc)
            r[c_ref] = str(ref)
            r[c_comm] = str(comm)
            r[c_cnt] = str(cnt)
            return r

        df_abc = pd.DataFrame([
            make_row("双渠道测试公司", "91330100TEST00001X", "ABC_1", "1000.55", "10.05", "9.91", "12"),
            make_row("仅农行商户", "91330100TEST00002X", "ABC_2", "500.00", "0", "5.00", "3"),
        ])
        df_ll = pd.DataFrame([
            make_row("双渠道测试公司", "91330100TEST00001X", "LL_1", "2000.45", "0.00", "20.00", "25"),
            make_row("仅连连商户", "91330100TEST00003X", "LL_2", "300.25", "10.25", "2.90", "4"),
        ])

        merged = core_service.merge_income_df(df_abc, df_ll, core_service.INC_HEADERS, log=lambda *a, **k: None)
        self.assertEqual(len(merged), 3)
        by_name = {r["名称（姓名）"]: r for _, r in merged.iterrows()}

        dual = by_name["双渠道测试公司"]
        self.assertEqual(Decimal(dual[c_inc]), Decimal("3001"))
        self.assertEqual(Decimal(dual[c_ref]), Decimal("10.05"))
        self.assertEqual(Decimal(dual[c_comm]), Decimal("29.91"))
        self.assertEqual(int(dual[c_cnt]), 37)

        self.assertEqual(Decimal(by_name["仅农行商户"][c_inc]), Decimal("500"))
        self.assertEqual(Decimal(by_name["仅连连商户"][c_inc]), Decimal("300.25"))
        self.assertEqual(list(merged["序号"]), ["1", "2", "3"])

    def test_identity_merge_warns_on_multi_channel_ids(self):
        logs = []
        df1 = pd.DataFrame([{
            "序号": "1",
            "名称（姓名）": "双渠道测试公司",
            "统一社会信用代码（纳税人识别号）": "91330100TEST00001X",
            "店铺（用户）唯一标识码*": "ABC_1",
            "结算（支付）账户信息": "62220001",
        }])
        df2 = pd.DataFrame([{
            "序号": "1",
            "名称（姓名）": "双渠道测试公司",
            "统一社会信用代码（纳税人识别号）": "91330100TEST00001X",
            "店铺（用户）唯一标识码*": "LL_1",
            "结算（支付）账户信息": "weixiao_1",
        }])
        out = core_service.merge_identity_df(df1, df2, core_service.ID_HEADERS, log=logs.append)
        self.assertEqual(len(out), 1)
        self.assertTrue(any("[WARN]" in m for m in logs))


if __name__ == "__main__":
    unittest.main()
