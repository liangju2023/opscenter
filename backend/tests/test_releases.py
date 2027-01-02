import unittest
from unittest.mock import MagicMock

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.security import COOKIE
from app.db.connection import transaction
from app.main import app
from app.release_cli import Artifact, dispatch
from app.services.builds import Source, enqueue, start
from app.services.releases import Application, Decision, Submission, check_submission, decision


APPLICATION = dict(name="应用服务", slug="order-api", repository="https://git.example.org/team/order.git")
PROPOSAL = dict(target_id=2, artifact_id=3, current_id=7, config_hash="a" * 64, note="修复订单查询")


class ReleaseTests(unittest.TestCase):
    def test_repository_is_an_identifier(self):
        self.assertEqual(Application(**APPLICATION).repository, "https://git.example.org/team/order")
        for url in ("http://host/org/app", "https://user:pass@host/o/r", "https://host/org/r?token=x",
                    "https://host/org/../r", "https://host/o/r#main", "file:///opt/app"):
            with self.subTest(url=url), self.assertRaises(ValidationError):
                Application(**{**APPLICATION, "repository": url})
        for change in ({"slug": "../app"}, {"command": "build"}, {"slug": "a/b"}):
            with self.assertRaises(ValidationError):
                Application(**{**APPLICATION, **change})

    def test_artifact_requires_exact_image_id_and_full_revision(self):
        image = dict(slug="order-api", version="v1", git_sha="0" * 40,
                     repository=APPLICATION["repository"], image_id="sha256:" + "f" * 64)
        Artifact(**image)
        for change in ({"version": "../1"}, {"image_id": "app:latest"}, {"git_sha": "1234567"}):
            with self.assertRaises(ValidationError):
                Artifact(**{**image, **change})
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = {"repository": "https://git.example.org/team/other"}
        with self.assertRaisesRegex(ValueError, "镜像来源"):
            dispatch(db, "import", image)

    def test_stale_submissions_and_invalid_rollbacks(self):
        row = dict(current_id=7, config_hash="a" * 64, artifact_id=2, rollback_id=3)
        check_submission(row, Submission(**PROPOSAL, rollback=True))
        for change in ({"artifact_id": 2}, {"current_id": None}, {"config_hash": "b" * 64},
                       {"artifact_id": 1, "rollback": True}):
            with self.assertRaises(HTTPException) as err:
                check_submission(row, Submission(**{**PROPOSAL, **change}))
            self.assertEqual(err.exception.status_code, 409)

    def test_approval_and_cancellation_states(self):
        approve = Decision(action="approve")
        for env in ("stage", "prod", "dev", "test"):
            row = dict(environment=env, status="pending", requester_id=1)
            self.assertEqual(decision(row, approve, 2)[0], "approved")
            if env in ("stage", "prod"):
                with self.assertRaises(HTTPException) as err:
                    decision(row, approve, 1)
                self.assertEqual(err.exception.status_code, 403)
            else:
                self.assertEqual(decision(row, approve, 1)[0], "approved")
            with self.assertRaises(HTTPException):
                decision(row, Decision(action="reject", note="  "), 2)
        self.assertEqual(decision({"status": "approved"}, Decision(action="cancel"), 1)[0], "cancelled")
        for action in ("approve", "cancel", "reject"):
            with self.assertRaises(HTTPException):
                decision({"status": "running"}, Decision(action=action), 1)

    def test_revoked_reviewers_cannot_authorize_deployment(self):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [
            dict(target_id=4, requester_id=1, reviewer_id=2), {"status": "approved"}, {"n": 1},
        ]
        self.assertTrue(dispatch(db, "claim", {"id": 1})["cancelled"])
        statements = [call.args[0] for call in db.execute.call_args_list]
        self.assertTrue(any("SET status='cancelled'" in q for q in statements))
        self.assertFalse(any("SET status='running'" in q for q in statements))


class BuildTests(unittest.TestCase):
    def test_source_rejects_invalid_refs_and_extra_fields(self):
        source = dict(slug="order-api", branch="main", directory="/srv/order", auto_build=False,
                      local_only=False, repository=APPLICATION["repository"])
        Source(**source)
        for bad in ("-o", "a..b", "main:refs/main", "feature/.bad", "foo.lock", "foo//bar", "x~1"):
            with self.assertRaises(ValidationError):
                Source(**{**source, "branch": bad})
        with self.assertRaises(ValidationError):
            Source(**source, command="extra")

    def test_queue_rejects_uncertain_or_busy_source(self):
        for replies in ([None], [{"revision": 2}], [{"revision": 1}, {"id": 5}]):
            db = MagicMock()
            db.execute.return_value.fetchone.side_effect = replies
            with self.assertRaises(HTTPException) as err:
                enqueue(db, 1, 1, 4)
            self.assertEqual(err.exception.status_code, 409)

    def test_cancelled_or_stale_queue_item_cannot_run(self):
        db = MagicMock()
        data = dict(app_id=1, revision=1, queued_id=2, git_sha="a" * 40)
        db.execute.return_value.fetchone.side_effect = [{"revision": 1}, None]
        self.assertIn("skip", start(db, data))
        db.execute.return_value.fetchone.side_effect = [{"revision": 2}]
        with self.assertRaises(ValueError):
            start(db, data)

    def test_demoted_requester_is_cancelled_before_build(self):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [
            {"revision": 1}, {"status": "queued", "id": 2, "requester_id": 5}, None,
        ]
        result = start(db, dict(app_id=1, revision=1, queued_id=2, git_sha="a" * 40))
        self.assertIn("权限", result["skip"])
        self.assertIn("cancelled", db.execute.call_args.args[0])


class ReleaseApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_requires_session_and_writes_require_admin_and_header(self):
        db = MagicMock()
        app.dependency_overrides[transaction] = lambda: db
        self.addCleanup(app.dependency_overrides.pop, transaction)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test/api/v1/") as client:
            self.assertEqual((await client.get("releases")).status_code, 401)
            client.cookies.set(COOKIE, "test")
            db.execute.return_value.fetchall.return_value = []
            for role in ("operator", "viewer", "admin"):
                db.execute.return_value.fetchone.return_value = {"id": 1, "role": role}
                self.assertEqual((await client.get("releases")).status_code, 200)
                headers = {} if role == "admin" else {"X-OpsCenter": "1"}
                for path, body in [("releases/apps", APPLICATION), ("releases", PROPOSAL),
                                   ("releases/1/review", {"action": "approve"}),
                                   ("releases/apps/1/builds", {"revision": 1}),
                                   ("releases/builds/1/cancel", {})]:
                    result = await client.post(path, json=body, headers=headers)
                    self.assertEqual(result.status_code, 403)
