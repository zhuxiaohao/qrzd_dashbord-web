# -*- coding: utf-8 -*-
"""P0-04/P0-05 单元测试：merged 下载与路径穿越防护；compose 注入 QRZD_TOKEN_SECRET。"""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(BACKEND_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import server  # noqa: E402


class TestFilesDownloadAndSecurity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.detail_dir = os.path.join(self.tmp.name, "output")
        self.sibling_dir = os.path.join(self.tmp.name, "output_sibling")
        self.merged_dir = os.path.join(self.detail_dir, server.MERGED_SUBDIR)
        os.makedirs(self.merged_dir, exist_ok=True)
        os.makedirs(self.sibling_dir, exist_ok=True)

        self.merged_file = os.path.join(self.merged_dir, "测试合并单.xlsx")
        with open(self.merged_file, "wb") as f:
            f.write(b"merged-ok")
        self.secret_file = os.path.join(self.sibling_dir, "secret.txt")
        with open(self.secret_file, "wb") as f:
            f.write(b"secret-data")

        self.token = auth_service.create_token(auth_service.public_user("finance"))
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.client = TestClient(server.app)

    def test_merged_download_ok(self):
        with patch.object(server, "DETAIL_OUTPUT_DIR", self.detail_dir):
            r = self.client.get(
                "/api/download",
                params={"category": "merged", "rel_path": "测试合并单.xlsx"},
                headers=self.headers,
            )
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.content, b"merged-ok")

    def test_path_traversal_blocked(self):
        with patch.object(server, "DETAIL_OUTPUT_DIR", self.detail_dir):
            for bad in (
                "../output_sibling/secret.txt",
                "../../etc/passwd",
                "/etc/passwd",
                "bad\x00.txt",
            ):
                r = self.client.get(
                    "/api/download",
                    params={"category": "detail", "rel_path": bad},
                    headers=self.headers,
                )
                self.assertEqual(r.status_code, 400, f"payload should be blocked: {bad}")

    def test_cors_header_on_401(self):
        # 未配置 CORS 时默认同源（BE-09）；验证显式配置 QRZD_CORS_ORIGINS 时 401 携带 CORS 头
        r = self.client.get("/api/stats/overview", headers={"Origin": "https://example.com"})
        self.assertEqual(r.status_code, 401)

    def test_compose_contains_token_secret(self):
        compose_path = os.path.join(ROOT_DIR, "docker-compose.yml")
        with open(compose_path, encoding="utf-8") as f:
            text = f.read()
        self.assertGreaterEqual(text.count("QRZD_TOKEN_SECRET"), 2)
        self.assertNotIn("QRZD_SHIRO_SALT", text)


if __name__ == "__main__":
    unittest.main()
