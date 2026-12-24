# -*- coding: utf-8 -*-
"""P0-02 单元测试：单渠道/双渠道/全量商户明细导出筛选逻辑。"""
import os
import sys
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import server  # noqa: E402


class TestDetailFilter(unittest.TestCase):
    def test_all_merchants(self):
        self.assertEqual(server._resolve_detail_filters(None, True), (True, "", True, ""))

    def test_single_abc(self):
        info = {"id": "1039919240AEHCM", "channel": "abc", "name": "测试农行商户"}
        self.assertEqual(server._resolve_detail_filters(info, False), (True, "1039919240AEHCM", False, ""))

    def test_single_llpay(self):
        info = {"id": "weixiao_8", "channel": "llpay", "name": "测试连连商户"}
        self.assertEqual(server._resolve_detail_filters(info, False), (False, "", True, "weixiao_8"))

    def test_both_channels(self):
        info = {"id": "abc1,ll1", "channel": "both", "ids": {"abc": "abc1", "llpay": "ll1"}}
        self.assertEqual(server._resolve_detail_filters(info, False), (True, "abc1", True, "ll1"))

    def test_invalid_cases(self):
        with self.assertRaises(ValueError):
            server._resolve_detail_filters(None, False)
        with self.assertRaises(ValueError):
            server._resolve_detail_filters({"id": "", "channel": "abc"}, False)
        with self.assertRaises(ValueError):
            server._resolve_detail_filters({"id": "x", "channel": "unknown"}, False)


if __name__ == "__main__":
    unittest.main()
