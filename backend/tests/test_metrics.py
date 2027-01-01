import unittest
from unittest.mock import MagicMock, patch

import httpx
from pydantic import ValidationError

from app.api.v1.metrics import Sample
from app.core.security import COOKIE, digest
from app.db.connection import transaction
from app.main import app


SAMPLE = dict(cpu=12.4, cores=8, memory_total=2**34, memory_available=2**32,
              disk_total=2**40, disk_free=2**39, interface="en0", rx=1024, tx=24)


class SampleTests(unittest.TestCase):
    def test_missing_network_is_not_zero(self):
        self.assertIsNone(Sample(**dict(SAMPLE, rx=None, tx=None)).rx)
        self.assertEqual(Sample(**dict(SAMPLE, rx=0, tx=0)).rx, 0)

    def test_validate_ranges_and_server_managed_fields(self):
        for bad in (dict(cpu=101), dict(cpu=float("nan")), dict(cpu=-1), dict(cores=False),
                    dict(memory_available=2**35), dict(memory_total=0), dict(disk_free=-1),
                    dict(disk_total=1), dict(rx=-1), dict(tx=None), dict(rx=2**63),
                    dict(interface="en0\n"), dict(asset_id=1), dict(sampled_at="yesterday")):
            with self.subTest(fields=list(bad)), self.assertRaises(ValidationError):
                Sample(**{**SAMPLE, **bad})


class MonitorAuthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = MagicMock()
        app.dependency_overrides[transaction] = lambda: self.db
        self.addCleanup(app.dependency_overrides.pop, transaction)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                        base_url="http://test/api/v1/")
        self.addAsyncCleanup(self.client.aclose)
        self.path = "assets/1/metrics"
        self.header = {"Authorization": "Bearer reporter"}

    async def test_reporter_cannot_read_and_session_cannot_report(self):
        response = await self.client.get("hosts", headers=self.header)
        self.assertEqual(response.status_code, 401)
        self.client.cookies.set(COOKIE, "session")
        response = await self.client.post(self.path, json=SAMPLE, headers={"X-OpsCenter": "1"})
        self.assertEqual(response.status_code, 401)
        self.db.execute.assert_not_called()

    async def test_invalid_credentials_offline_and_too_frequent_reports(self):
        fetch = self.db.execute.return_value.fetchone
        for rows, code in [([None], 403), ([{"lifecycle": "已下线"}], 403),
                           ([{"lifecycle": "使用中"}, None], 429)]:
            fetch.side_effect = rows
            response = await self.client.post(self.path, json=SAMPLE, headers=self.header)
            self.assertEqual(response.status_code, code)
            self.assertNotIn("reporter", response.text)
        for call in self.db.execute.call_args_list:
            self.assertNotIn("INSERT", call.args[0])
            self.assertNotIn("reporter", call.args[1])

    @patch("app.api.v1.metrics.evaluate")
    async def test_accepted_sample_uses_asset_and_token_digest(self, evaluate):
        self.db.execute.return_value.fetchone.side_effect = [{"lifecycle": "使用中"}, {"asset_id": 1}]
        response = await self.client.post(self.path, json=SAMPLE, headers=self.header)
        self.assertEqual(response.status_code, 201)
        evaluate.assert_called_once_with(self.db, 1)
        calls = self.db.execute.call_args_list
        self.assertEqual(calls[0].args[1], (1, digest("reporter")))
        self.assertEqual(calls[2].args[1], {**SAMPLE, "id": 1})

    async def test_empty_dashboard_and_missing_asset(self):
        self.client.cookies.set(COOKIE, "session")
        self.db.execute.return_value.fetchone.return_value = {"id": 2, "role": "viewer"}
        self.db.execute.return_value.fetchall.return_value = []
        response = await self.client.get("hosts")
        self.assertEqual(response.json(), {"hosts": [], "samples": []})
        self.assertEqual((await self.client.get("hosts?asset_id=4")).status_code, 404)
