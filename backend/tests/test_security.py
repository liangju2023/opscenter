import secrets
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.security import Grant, grant
from app.api.v1.ssh import authorize
from app.core.security import COOKIE
from app.db.connection import transaction
from app.main import app


def payload():
    return dict(account_id=2, asset_id=4, group_name="应用服务", environment="测试",
                version=1, revision=str(uuid4()), minutes=60, reason="值班排查")


class AccessTests(unittest.TestCase):
    def test_scope_and_duration_are_explicit(self):
        for bad in (dict(account_id=True), dict(asset_id=0), dict(minutes=-1), dict(minutes=720),
                    dict(reason="  "), dict(environment="全部"), dict(group_name=""),
                    dict(revision="invalid"), dict(login_name="other")):
            with self.subTest(fields=bad), self.assertRaises(ValidationError):
                Grant.model_validate({**payload(), **bad})

    def test_invalid_target_stale_scope_and_duplicate_cannot_grant(self):
        for replies in ([None], [{"valid": True}, None], [{"valid": True}, {"name": "host"}, {"grant_id": 7}]):
            db = MagicMock()
            db.execute.return_value.fetchone.side_effect = replies
            with self.assertRaises(HTTPException) as error:
                grant(Grant(**payload()), db, {"id": 1})
            self.assertEqual(error.exception.status_code, 409)
            self.assertFalse(any("INSERT" in c.args[0] for c in db.execute.call_args_list))

    @patch("app.api.v1.ssh.connect")
    @patch("app.api.v1.ssh.read_profile")
    @patch("app.api.v1.ssh.current_user")
    @patch("app.api.v1.ssh.terminal_for")
    def test_only_exact_live_grant_can_open_terminal(self, lookup, current, profile, connect):
        revision = uuid4()
        current.return_value = {"role": "operator", "id": 2}
        profile.return_value = dict(ip="10.0.1.1", address="10.0.1.1", lifecycle="使用中",
                                    revision=revision, verified_at=True)
        lookup.return_value = {"grant_id": 12, "revision": revision}
        self.assertEqual(authorize(MagicMock(), 4, revision, True, 12)[0], 2)
        lookup.assert_called_once_with(connect.return_value.__enter__.return_value, 2, 4)
        for role, terminal, grant_id, rev in [("operator", False, 12, revision),
                                               ("operator", True, None, revision),
                                               ("operator", True, 11, revision),
                                               ("operator", True, 12, uuid4()),
                                               ("viewer", True, 12, revision)]:
            current.return_value = {"role": role, "id": 2}
            with self.assertRaises(HTTPException) as error:
                authorize(MagicMock(), 4, rev, terminal, grant_id)
            self.assertEqual(error.exception.status_code, 403)
        current.return_value = {"role": "operator", "id": 2}
        lookup.return_value = None
        with self.assertRaises(HTTPException):
            authorize(MagicMock(), 4, revision, True, 12)


class SecurityApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = MagicMock()
        app.dependency_overrides[transaction] = lambda: self.db
        self.addCleanup(app.dependency_overrides.pop, transaction)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                        base_url="http://test/api/v1/")
        self.addAsyncCleanup(self.client.aclose)

    async def test_only_admin_can_read_or_modify_access(self):
        self.assertEqual((await self.client.get("security/events")).status_code, 401)
        self.client.cookies.set(COOKIE, "test")
        for role in ("operator", "viewer"):
            self.db.execute.return_value.fetchone.return_value = {"id": 3, "role": role}
            for resource in ("summary", "events", "grants"):
                self.assertEqual((await self.client.get("security/" + resource)).status_code, 403)
            for method, path, body in [("POST", "security/grants", payload()), ("DELETE", "security/grants/1", None)]:
                response = await self.client.request(method, path, json=body, headers={"X-OpsCenter": "1"})
                self.assertEqual(response.status_code, 403)
        self.db.execute.return_value.fetchone.return_value = {"id": 1, "role": "admin"}
        self.assertEqual((await self.client.post("security/grants", json=payload())).status_code, 403)
        self.assertEqual((await self.client.delete("security/grants/1")).status_code, 403)

    @patch("app.api.v1.accounts.matches", return_value=False)
    async def test_failure_audit_keeps_no_raw_login_input(self, matches):
        self.db.execute.return_value.fetchone.return_value = None
        password = secrets.token_urlsafe(18)
        res = await self.client.post("auth/login", headers={"X-OpsCenter": "1"},
                                     json={"username": "unknown-name", "password": password})
        self.assertEqual(res.status_code, 401)
        self.assertNotIn(password, res.text)
        sql, args = self.db.execute.call_args.args
        self.assertIn("INSERT INTO auth_events", sql)
        self.assertEqual(args, (None,))
        self.assertNotIn(password, str(self.db.execute.call_args_list))
