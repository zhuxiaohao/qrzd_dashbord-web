# -*- coding: utf-8 -*-
"""异常名单运营跟进留痕服务与接口单元测试。"""
import os
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import tests.test_helpers as test_helpers  # noqa: E402
test_helpers.install_test_local_users()

import auth_service  # noqa: E402
import followup_service  # noqa: E402
import server  # noqa: E402


class _FakeCursor:
    def __init__(self, state):
        self.state = state
        self._last = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=()):
        s = " ".join(sql.split())
        if s.startswith("SELECT status FROM qrzd_ops_followup"):
            et, ek = params
            rec = self.state["records"].get((et, ek))
            self._last = [{"status": rec["status"]}] if rec else []
        elif s.startswith("INSERT INTO qrzd_ops_followup "):
            et, ek, name, st, assignee, note, op, dt = params
            self.state["records"][(et, ek)] = {
                "entity_type": et,
                "entity_key": ek,
                "entity_name": name,
                "status": st,
                "assignee": assignee,
                "note": note,
                "updated_by": op,
                "updated_at": dt,
            }
            self._last = []
        elif s.startswith("INSERT INTO qrzd_ops_followup_log"):
            et, ek, from_st, to_st, assignee, note, op, dt = params
            self.state["logs"].append({
                "id": len(self.state["logs"]) + 1,
                "entity_type": et,
                "entity_key": ek,
                "from_status": from_st,
                "to_status": to_st,
                "assignee": assignee,
                "note": note,
                "operator": op,
                "created_at": dt,
            })
            self._last = []
        elif "FROM qrzd_ops_followup WHERE entity_type = %s AND entity_key IN" in s:
            et = params[0]
            keys = params[1:]
            self._last = [
                dict(self.state["records"][(et, k)])
                for k in keys
                if (et, k) in self.state["records"]
            ]
        elif "FROM qrzd_ops_followup_log" in s:
            et, ek, lim = params
            items = [
                dict(x) for x in self.state["logs"]
                if x["entity_type"] == et and x["entity_key"] == ek
            ]
            items.reverse()
            self._last = items[:lim]
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")

    def fetchone(self):
        return self._last[0] if self._last else None

    def fetchall(self):
        return list(self._last)


class _FakeConn:
    def __init__(self, state):
        self.state = state
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return _FakeCursor(self.state)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


class TestFollowups(unittest.TestCase):
    def setUp(self):
        self.state = {"records": {}, "logs": []}
        self.client = TestClient(server.app)
        self.ops_token = auth_service.create_token(auth_service.public_user("ops"))
        self.admin_token = auth_service.create_token(auth_service.public_user("admin"))
        self.finance_token = auth_service.create_token(auth_service.public_user("finance"))

    def _fake_conn(self, *_args, **_kwargs):
        return _FakeConn(self.state)

    def test_auth_and_role_guards(self):
        r401 = self.client.get("/api/ops/followups?entity_type=silent_merchant&keys=M1")
        self.assertEqual(r401.status_code, 401)
        r403 = self.client.get(
            "/api/ops/followups?entity_type=silent_merchant&keys=M1",
            headers={"Authorization": f"Bearer {self.finance_token}"},
        )
        self.assertEqual(r403.status_code, 403)
        r403_post = self.client.post(
            "/api/ops/followups",
            json={"entity_type": "silent_merchant", "entity_key": "M1", "status": "following"},
            headers={"Authorization": f"Bearer {self.finance_token}"},
        )
        self.assertEqual(r403_post.status_code, 403)

    def test_validation_rejects_bad_type_status_and_too_many_keys(self):
        headers = {"Authorization": f"Bearer {self.ops_token}"}
        r_bad_type = self.client.post(
            "/api/ops/followups",
            json={"entity_type": "invalid", "entity_key": "M1", "status": "following"},
            headers=headers,
        )
        self.assertEqual(r_bad_type.status_code, 400)
        r_bad_status = self.client.post(
            "/api/ops/followups",
            json={"entity_type": "silent_merchant", "entity_key": "M1", "status": "unknown"},
            headers=headers,
        )
        self.assertEqual(r_bad_status.status_code, 400)
        too_many = ",".join(f"M{i}" for i in range(201))
        r_many = self.client.get(
            f"/api/ops/followups?entity_type=silent_merchant&keys={too_many}",
            headers=headers,
        )
        self.assertEqual(r_many.status_code, 400)

    def test_upsert_batch_query_and_history_flow(self):
        headers = {"Authorization": f"Bearer {self.ops_token}"}
        with patch.object(followup_service.core_service, "get_db_connection", side_effect=self._fake_conn), \
             patch.object(server.audit_service, "log") as mock_audit:
            r1 = self.client.post(
                "/api/ops/followups",
                json={
                    "entity_type": "silent_merchant",
                    "entity_key": "M001",
                    "entity_name": "测试商户A",
                    "status": "following",
                    "assignee": "运营",
                    "note": "已电话联系",
                },
                headers=headers,
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()["data"]["from_status"], "")
            self.assertEqual(r1.json()["data"]["status"], "following")

            r2 = self.client.post(
                "/api/ops/followups",
                json={
                    "entity_type": "silent_merchant",
                    "entity_key": "M001",
                    "entity_name": "测试商户A",
                    "status": "recovered",
                    "assignee": "管理员",
                    "note": "已恢复下单",
                },
                headers={"Authorization": f"Bearer {self.admin_token}"},
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["data"]["from_status"], "following")
            self.assertEqual(mock_audit.call_count, 2)

            r_get = self.client.get(
                "/api/ops/followups?entity_type=silent_merchant&keys=M001,M002",
                headers=headers,
            )
            self.assertEqual(r_get.status_code, 200)
            data_map = r_get.json()["data"]
            self.assertIn("M001", data_map)
            self.assertNotIn("M002", data_map)
            self.assertEqual(data_map["M001"]["status"], "recovered")

            r_hist = self.client.get(
                "/api/ops/followups/history?entity_type=silent_merchant&entity_key=M001",
                headers=headers,
            )
            self.assertEqual(r_hist.status_code, 200)
            hist = r_hist.json()["data"]
            self.assertEqual(len(hist), 2)
            self.assertEqual(hist[0]["from_status"], "following")
            self.assertEqual(hist[0]["to_status"], "recovered")
            self.assertEqual(hist[1]["from_status"], "")
            self.assertEqual(hist[1]["to_status"], "following")


if __name__ == "__main__":
    unittest.main()
