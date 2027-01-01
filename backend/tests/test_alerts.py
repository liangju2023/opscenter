from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.alerts import Action, Rules, handle, save_rules
from app.core.security import COOKIE
from app.db.connection import transaction
from app.main import app
from app.services.alerts import consecutive, evaluate


NOW = datetime.now(timezone.utc)
RULES = dict(version=1, cpu=90, memory=90, disk=90, consecutive=3, timeout=60)


def sample(age, cpu):
    return dict(sampled_at=NOW-timedelta(seconds=age), cpu=cpu, memory=10, disk=54)


class EvaluationTests(unittest.TestCase):
    def test_exact_threshold_requires_uninterrupted_run(self):
        current = [sample(0, 90), sample(10, 92)]
        self.assertFalse(consecutive(current, "cpu", RULES))
        self.assertTrue(consecutive(current+[sample(20, 99)], "cpu", RULES))
        self.assertFalse(consecutive(current+[sample(20, 89.9)], "cpu", RULES))
        self.assertFalse(consecutive(current+[sample(46, 99)], "cpu", RULES))

    @patch("app.services.alerts.event")
    def test_repeated_hit_preserves_owner_and_recovers_timeout(self, event):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = dict(RULES, changed_at=NOW)
        db.execute.return_value.fetchall.side_effect = [
            [sample(0, 97)], [{"metric": "cpu", "id": 4}, {"metric": "timeout", "id": 7}]
        ]
        evaluate(db, 10)
        event.assert_called_once_with(db, 7, "自动恢复", "已重新收到主机指标")
        writes = [c.args[0] for c in db.execute.call_args_list if "UPDATE alerts" in c.args[0]]
        self.assertTrue(any("hits=hits+1" in sql for sql in writes))
        self.assertFalse(any("owner_id" in sql for sql in writes))

    def test_rule_limits_and_conflict(self):
        for bad in (dict(cpu=0), dict(disk=101), dict(memory=True), dict(timeout=34),
                    dict(timeout=3601), dict(consecutive=0), dict(consecutive=11)):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                Rules(**{**RULES, **bad})
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = dict(RULES, version=2)
        with self.assertRaises(HTTPException) as failure:
            save_rules(Rules(**RULES), db, {"id": 1})
        self.assertEqual(failure.exception.status_code, 409)

    def test_invalid_actions_leave_incident_unchanged(self):
        base = dict(closed_at=None, recovered_at=None, owner_id=None, version=1)
        for fields, action, note, status in [
            ({}, "close", "premature", 409), ({"version": 2}, "claim", "", 409),
            ({"owner_id": 1}, "claim", "", 409), ({"closed_at": NOW}, "note", "late", 409),
            ({"recovered_at": NOW}, "close", "   ", 422), ({}, "note", "a\x00b", 422),
        ]:
            db = MagicMock()
            db.execute.return_value.fetchone.return_value = {**base, **fields}
            with self.subTest(fields=fields, action=action), self.assertRaises(HTTPException) as failure:
                handle(4, Action(version=1, action=action, note=note), db, {"id": 1})
            self.assertEqual(failure.exception.status_code, status)
            self.assertEqual(db.execute.call_count, 1)


class AlertAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_anonymous_viewer_and_write_header(self):
        db = MagicMock()
        app.dependency_overrides[transaction] = lambda: db
        self.addCleanup(app.dependency_overrides.pop, transaction)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test/api/v1/") as client:
            for path in ("alerts", "alerts/summary", "alerts/1"):
                self.assertEqual((await client.get(path)).status_code, 401)
            client.cookies.set(COOKIE, "test")
            for method, path, body in [("PUT", "alerts/rules", RULES),
                                       ("POST", "alerts/1/actions", {"action": "claim", "version": 1})]:
                for role, headers in [("viewer", {"X-OpsCenter": "1"}), ("admin", {})]:
                    db.execute.return_value.fetchone.return_value = {"id": 1, "role": role}
                    res = await client.request(method, path, json=body, headers=headers)
                    self.assertEqual(res.status_code, 403)
