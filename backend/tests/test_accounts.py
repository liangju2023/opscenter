import secrets
import unittest
from unittest.mock import MagicMock

import httpx

from app.core.security import COOKIE, digest, hasher
from app.db.connection import transaction
from app.main import app


class AccountTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = MagicMock()
        app.dependency_overrides[transaction] = lambda: self.db
        self.addCleanup(app.dependency_overrides.pop, transaction)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                        base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.headers = {"X-OpsCenter": "1"}
        self.password = secrets.token_urlsafe(18)
        self.credentials = {"username": "member", "password": self.password}
        self.user = {"id": 1, "username": "member", "role": "viewer"}

    async def test_authentication_and_admin_required(self):
        self.assertEqual((await self.client.get("/api/v1/accounts")).status_code, 401)
        self.client.cookies.set(COOKIE, "test")
        self.db.execute.return_value.fetchone.return_value = self.user
        for path in ("/api/v1/accounts", "/api/v1/account-events"):
            self.assertEqual((await self.client.get(path)).status_code, 403)
        denied = await self.client.post("/api/v1/accounts", headers=self.headers,
                                        json={**self.credentials, "role": "admin"})
        self.assertEqual(denied.status_code, 403)

    async def test_write_header_and_validation_redaction(self):
        response = await self.client.post("/api/v1/auth/logout")
        self.assertEqual(response.status_code, 403)
        invalid = await self.client.post("/api/v1/auth/setup", headers=self.headers,
                                          json={**self.credentials, "code": "", "invalid": self.password})
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn(self.password, invalid.text)

    async def test_bootstrap_requires_code_and_empty_database(self):
        for row, status in [(None, 400), ({"exists": True}, 409)]:
            self.db.execute.return_value.fetchone.return_value = row
            response = await self.client.post("/api/v1/auth/setup", headers=self.headers,
                                              json={**self.credentials, "code": "expired"})
            self.assertEqual(response.status_code, status)
            self.assertNotIn("set-cookie", response.headers)

    async def test_disabled_user_and_session_cookie(self):
        row = {**self.user, "password_hash": hasher.hash(self.password), "enabled": False}
        self.db.execute.return_value.fetchone.return_value = row
        login = "/api/v1/auth/login"
        response = await self.client.post(login, headers=self.headers, json=self.credentials)
        self.assertEqual(response.status_code, 401)
        row["enabled"] = True
        response = await self.client.post(login, headers=self.headers, json=self.credentials)
        self.assertEqual(response.json(), self.user)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        token = response.cookies[COOKIE]
        self.assertNotIn(token, response.text)
        self.assertEqual(self.db.execute.call_args.args[1][0], digest(token))

    async def test_admin_cannot_disable_self(self):
        self.client.cookies.set(COOKIE, "test")
        self.db.execute.return_value.fetchone.return_value = {**self.user, "role": "admin"}
        response = await self.client.patch("/api/v1/accounts/1", headers=self.headers,
                                           json={"role": "viewer", "enabled": False})
        self.assertEqual(response.status_code, 409)
