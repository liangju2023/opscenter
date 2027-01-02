from datetime import datetime, timedelta, timezone
import json
import os
import unittest
from unittest.mock import MagicMock, patch

import httpx

from app.ai import adapter
from app.main import app
from app.services.inspection import alert_facts, inspect_host, summarize


NOW = datetime.now(timezone.utc)
RULES = dict(cpu=90, memory=85, disk=90, version=5, consecutive=3)
ALERT = dict(asset_id=9, last_hit=NOW, triggered_at=NOW, observed=98, threshold=90, hits=5,
             state="pending", metric="cpu", version=3, name="secret-host", ip="192.0.2.1", note="private")
SETTINGS = adapter.Settings("https://example.invalid/analyze", "test", "private")


def sample(age, cpu):
    return dict(sampled_at=NOW-timedelta(seconds=age), cpu=cpu, memory=20.0, disk=30.0)


class InspectionTests(unittest.TestCase):
    def test_peak_and_current_threshold(self):
        rows = [sample(20, 90), sample(10, 100), sample(0, 20)]
        cpu = summarize(rows, RULES)[0]
        self.assertEqual(cpu["hits"], 2)
        self.assertEqual(cpu["peak_at"], rows[1]["sampled_at"])
        self.assertEqual(cpu["latest"], 20)
        self.assertEqual(cpu["average"], 70)
        self.assertEqual(summarize([], RULES), [])

    def test_gaps_including_edges_and_missing_samples(self):
        for rows, state, gaps in [
            ([], "数据不足", 1), ([sample(50, 12)], "数据过期", 2),
            ([sample(85, 29), sample(10, 20), sample(0, 5)], "需要关注", 1),
            ([sample(90, 10), sample(60, 11), sample(30, 12)], "未发现异常", 0),
        ]:
            db = MagicMock()
            db.execute.return_value.fetchone.side_effect = [
                dict(generated_at=NOW, lifecycle="使用中", active=0, enrolled_at=NOW-timedelta(seconds=90)), RULES,
            ]
            db.execute.return_value.fetchall.return_value = rows
            report = inspect_host(db, 9)
            self.assertEqual((report["state"], report["gap_count"]), (state, gaps))

    def test_model_input_excludes_asset_identity_and_free_text(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = {"n": 1}
        db.execute.return_value.fetchall.return_value = [sample(0, 98)]
        facts = alert_facts(db, ALERT)
        self.assertEqual(set(facts), {"observation", "window", "cpu", "memory", "disk", "status", "changes"})
        for forbidden in ("secret-host", "192.0.2.1", "private"):
            self.assertNotIn(forbidden, str(facts))
        db.execute.return_value.fetchall.return_value = []
        old = alert_facts(db, dict(ALERT, metric="timeout"))
        self.assertNotIn("cpu", old)
        self.assertIn("无法判断", old["window"])


class AdapterTests(unittest.TestCase):
    def test_opt_in_and_credentials(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(adapter.settings())
            os.environ.update(AI_ENABLED="1", AI_ENDPOINT="http://model/v1/chat/completions", AI_MODEL="demo")
            self.assertIsNone(adapter.settings())
            os.environ["AI_ALLOW_HTTP"] = "1"
            self.assertIsNotNone(adapter.settings())
            os.environ["AI_API_KEY"] = "private"
            self.assertIsNone(adapter.settings())
            for endpoint in ("https://account@model/api", "https://model/api?token=secret", "file:///tmp/test"):
                os.environ["AI_ENDPOINT"] = endpoint
                self.assertIsNone(adapter.settings())
            os.environ["AI_ENDPOINT"] = "https://model.local/v1/chat/completions"
            self.assertNotIn("private", repr(adapter.settings()))

    def test_only_known_evidence_is_returned(self):
        def payload(keys, **extra):
            output = dict(summary="待核查", possible_causes=[dict(reason="高负载", evidence=keys)],
                          suggested_checks=[], missing_information=[], **extra)
            return json.dumps({"choices": [{"message": {"content": json.dumps(output)}}]})
        facts = {"cpu": "CPU 使用率 98%"}
        self.assertEqual(adapter.parse(payload(["cpu"]), facts)["possible_causes"][0]["evidence"],
                         [facts["cpu"]])
        for value in ("invalid", payload([]), payload(["unknown"]), payload(["cpu"], command="x")):
            with self.assertRaises(adapter.InvalidResponse):
                adapter.parse(value, facts)

    @patch("app.ai.adapter.HTTPSConnection")
    def test_reject_redirects_and_oversized_responses(self, connection):
        response = connection.return_value.getresponse.return_value
        for status in (302, 200):
            response.status = status
            response.read1.return_value = b"x" * 8192
            with self.assertRaises(adapter.InvalidResponse):
                adapter.analyze(SETTINGS, {})
        self.assertEqual(connection.return_value.close.call_count, 2)


class AnalysisTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/")
        self.addAsyncCleanup(self.client.aclose)
        self.db = MagicMock()
        self.db.execute.return_value.fetchall.return_value = []
        for proc in (patch("app.api.v1.ai.connect"), patch("app.api.v1.ai.adapter.settings", return_value=SETTINGS),
                     patch("app.api.v1.ai.current_user"), patch("app.api.v1.ai.adapter.analyze")):
            obj = proc.start()
            self.addCleanup(proc.stop)
            setattr(self, proc.attribute, obj)
        self.connect.return_value.__enter__.return_value = self.db

    async def test_disabled_without_body_needs_no_db_or_model(self):
        self.settings.return_value = None
        response = await self.client.post("ai/analyze")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "AI_DISABLED")
        self.connect.assert_not_called()
        self.analyze.assert_not_called()

    async def test_denial_precedes_inference(self):
        for user, headers, code in [(None, {}, 401), ({"role": "viewer"}, {"X-OpsCenter": "1"}, 403),
                                    ({"role": "operator"}, {"X-OpsCenter": "1"}, 403),
                                    ({"role": "admin"}, {}, 403)]:
            self.current_user.return_value = user
            response = await self.client.post("ai/analyze", json={"alert_id": 1}, headers=headers)
            self.assertEqual(response.status_code, code)
        self.current_user.return_value = {"role": "admin", "id": 1}
        self.db.execute.return_value.fetchone.side_effect = [None, ALERT, {"exists": True}]
        for code in (404, 429):
            res = await self.client.post("ai/analyze", json={"alert_id": 1}, headers={"X-OpsCenter": "1"})
            self.assertEqual(res.status_code, code)
        self.analyze.assert_not_called()

    async def test_error_does_not_echo_provider_or_lose_audit(self):
        self.current_user.return_value = {"role": "admin", "id": 1}
        for failure, status in [(TimeoutError("private"), 504), (adapter.InvalidResponse("private"), 502)]:
            self.analyze.side_effect = failure
            self.db.execute.return_value.fetchone.side_effect = [ALERT, None, {"n": 0}]
            response = await self.client.post("ai/analyze", json={"alert_id": 1}, headers={"X-OpsCenter": "1"})
            self.assertEqual(response.status_code, status)
            self.assertNotIn("private", response.text)
            self.assertIn("UPDATE analysis_requests", self.db.execute.call_args.args[0])
            self.assertEqual(response.json()["request_id"], self.db.execute.call_args.args[1][-1])
