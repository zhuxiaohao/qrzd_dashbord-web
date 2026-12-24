# -*- coding: utf-8 -*-
"""任务输出打包（每次任务一个 zip）与文件列表/下载接口测试。"""
import os
import sys
import tempfile
import unittest
import zipfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import server  # noqa: E402


class TestPackageOutputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = self.tmp.name

    def _write(self, rel, content="data"):
        path = os.path.join(self.base, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return path

    def test_package_only_changed_files(self):
        old = self._write("旧文件.csv", "old")
        before = server._snapshot_output_files(self.base)
        new1 = self._write("子目录/新文件.xlsx", "new1")
        new2 = self._write("新文件.csv", "new2")
        # 覆盖旧文件也算变更
        with open(old, "w", encoding="utf-8") as fh:
            fh.write("old-updated")

        info = server.package_task_outputs("tax", self.base, before)
        self.assertIsNotNone(info)
        self.assertTrue(info["name"].startswith("税局报送_"))
        self.assertTrue(info["name"].endswith(".zip"))
        self.assertEqual(info["file_count"], 3)
        self.assertEqual(info["category"], "tax")
        self.assertTrue(os.path.isfile(os.path.join(self.base, *info["rel_path"].split("/"))))
        with zipfile.ZipFile(os.path.join(self.base, *info["rel_path"].split("/"))) as zf:
            names = sorted(zf.namelist())
        self.assertEqual(names, sorted(["旧文件.csv", "子目录/新文件.xlsx", "新文件.csv"]))
        self.assertIn(new1, [os.path.join(self.base, "子目录", "新文件.xlsx")])
        self.assertIn(new2, [os.path.join(self.base, "新文件.csv")])

    def test_no_change_returns_none(self):
        self._write("a.xlsx")
        before = server._snapshot_output_files(self.base)
        self.assertIsNone(server.package_task_outputs("detail", self.base, before))

    def test_zip_files_not_included_in_next_package(self):
        before = server._snapshot_output_files(self.base)
        self._write("a.xlsx", "1")
        first = server.package_task_outputs("detail", self.base, before)
        self.assertIsNotNone(first)
        # 第二次任务只新增 b.xlsx，打包内容不应混入上一轮 zip 或旧文件
        before2 = server._snapshot_output_files(self.base)
        self._write("b.xlsx", "2")
        second = server.package_task_outputs("detail", self.base, before2)
        self.assertIsNotNone(second)
        with zipfile.ZipFile(os.path.join(self.base, *second["rel_path"].split("/"))) as zf:
            self.assertEqual(zf.namelist(), ["b.xlsx"])
        self.assertTrue(first["name"].startswith("商户明细对账_"))

    def test_history_pruned(self):
        before = server._snapshot_output_files(self.base)
        self._write("a.xlsx")
        old_keep = server.PACKAGE_MAX_KEEP
        server.PACKAGE_MAX_KEEP = 2
        self.addCleanup(setattr, server, "PACKAGE_MAX_KEEP", old_keep)
        pkg_dir = os.path.join(self.base, server.PACKAGE_DIRNAME, "tax")
        os.makedirs(pkg_dir, exist_ok=True)
        # 预先放入 3 个旧 zip
        for i in range(3):
            p = os.path.join(pkg_dir, f"old_{i}.zip")
            with open(p, "wb") as fh:
                fh.write(b"x")
            os.utime(p, (1000 + i, 1000 + i))
        server.package_task_outputs("tax", self.base, before)
        zips = [f for f in os.listdir(pkg_dir) if f.endswith(".zip")]
        self.assertEqual(len(zips), 2)

    def test_files_api_separates_packages(self):
        from fastapi.testclient import TestClient
        old_base = server.DETAIL_OUTPUT_DIR
        self.addCleanup(setattr, server, "DETAIL_OUTPUT_DIR", old_base)
        server.DETAIL_OUTPUT_DIR = self.base
        self._write("农行-订单明细-测试-123.xlsx", "x")
        before = server._snapshot_output_files(self.base)
        self._write("农行-订单明细-测试2-456.xlsx", "y")
        info = server.package_task_outputs("detail", self.base, before)

        token = auth_service.create_token(auth_service.public_user("admin"))
        client = TestClient(server.app)
        resp = client.get("/api/files?category=detail", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        names = [f["name"] for f in body["files"]]
        self.assertIn("农行-订单明细-测试2-456.xlsx", names)
        self.assertNotIn(info["name"], names)
        self.assertFalse(any("_packages" in f["rel_path"] for f in body["files"]))
        pkg_names = [p["name"] for p in body["packages"]]
        self.assertIn(info["name"], pkg_names)
        self.assertEqual(body["packages"][0]["file_count"], 1)
        self.assertEqual(body["packages"][0]["module"], "detail")

        # 打包 zip 可通过 /api/download 下载
        rel = body["packages"][0]["rel_path"]
        dl = client.get("/api/download", params={"category": "detail", "rel_path": rel},
                        headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(dl.status_code, 200)
        self.assertTrue(dl.content.startswith(b"PK"))


if __name__ == "__main__":
    unittest.main()
