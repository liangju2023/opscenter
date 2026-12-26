import unittest
from unittest.mock import patch

import httpx
import psycopg

from app.main import app


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )
        self.addAsyncCleanup(self.client.aclose)

    async def test_liveness_is_independent_of_database(self):
        result = await self.client.get("/api/v1/health")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"status": "ok"})

    @patch.dict("os.environ", PGHOST="test-db")
    @patch("app.db.health.psycopg.connect")
    async def test_readiness_checks_database(self, connect):
        db = connect.return_value.__enter__.return_value
        db.execute.return_value.fetchone.return_value = (1,)
        result = await self.client.get("/api/v1/ready")
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["database"])
        db.execute.assert_called_once_with("SELECT 1")

    @patch.dict("os.environ", PGHOST="test-db")
    @patch("app.db.health.psycopg.connect", side_effect=psycopg.OperationalError("private"))
    async def test_connection_failure_does_not_expose_details(self, connect):
        result = await self.client.get("/api/v1/ready")
        self.assertEqual(result.status_code, 503)
        self.assertFalse(result.json()["database"])
        self.assertNotIn("private", result.text)

    async def test_analysis_disabled(self):
        result = await self.client.post("/api/v1/ai/analyze", json={"alert_id": "alert-001"})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json()["code"], "AI_DISABLED")
        self.assertTrue(result.json()["request_id"])
