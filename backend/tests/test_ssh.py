import os
import secrets
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import asyncssh
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.websockets import WebSocket

from app.api.v1.ssh import Settings, authorize, public_view, same_origin
from app.services.ssh import check_target, connection, create_identity, login_key, server_key


def host_key():
    return asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()


class SSHTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, SSH_MASTER_KEY=secrets.token_hex(32), COOKIE_SECURE="0")
        env.start()
        self.addCleanup(env.stop)

    def test_login_key_bound_to_asset_and_original_master(self):
        public, sealed = create_identity(1)
        row = dict(asset_id=1, sealed_key=sealed)
        self.assertNotIn(b"PRIVATE KEY", sealed)
        self.assertEqual(login_key(row).convert_to_public(), asyncssh.import_public_key(public))
        with self.assertRaises(HTTPException):
            login_key(dict(row, asset_id=2))
        for replacement in ("", "invalid", secrets.token_hex(32)):
            with patch.dict(os.environ, SSH_MASTER_KEY=replacement), self.assertRaises(HTTPException):
                login_key(row)

    def test_profile_does_not_expose_private_material(self):
        public, sealed = create_identity(1)
        result = public_view(dict(revision=uuid4(), username="ops", port=22, host_key=host_key(),
                                  public_key=public, sealed_key=sealed, verified_at=None,
                                  last_result=None, checked_at=None, ip="10.0.1.2", address="10.0.1.1"))
        self.assertNotIn("sealed_key", result)
        self.assertTrue(result["address_changed"])
        self.assertTrue(result["fingerprint"].startswith("SHA256:"))

    def test_reject_invalid_ssh_inputs(self):
        pin = host_key()
        for value in ("SHA256:abc", "ssh-ed25519 invalid", pin + "\n" + pin, "-----BEGIN PRIVATE KEY-----"):
            with self.assertRaises(HTTPException):
                server_key(value)
        for bad in (dict(ip="10.0.1.2"), dict(port=0), dict(username="a b"), dict(password="invalid")):
            with self.assertRaises(ValidationError):
                Settings.model_validate({**dict(version=1, username="ops", port=22, host_key=pin), **bad})

    def test_blocked_destinations_and_changed_address(self):
        for addr in ("::1", "127.0.0.1", "::ffff:127.0.0.1", "169.254.1.1", "fe80::1", "0.0.0.0", "224.0.0.1"):
            with self.assertRaises(HTTPException):
                check_target(dict(ip=addr, lifecycle="使用中"))
        with self.assertRaises(HTTPException):
            check_target(dict(ip="10.0.1.2", lifecycle="已下线"))
        with self.assertRaises(HTTPException):
            connection(dict(ip="10.0.1.2", address="10.0.1.1", lifecycle="使用中"))

    def test_origin_must_include_scheme_and_port(self):
        def matches(origin):
            return same_origin(WebSocket(dict(type="websocket", scheme="ws", path="/",
                headers=[(b"host", b"localhost:8080"), (b"origin", origin)]), MagicMock(), MagicMock()))
        self.assertTrue(matches(b"http://localhost:8080"))
        for origin in (b"null", b"http://localhost", b"http://elsewhere:8080", b"https://localhost:8080"):
            self.assertFalse(matches(origin))
        os.environ["COOKIE_SECURE"] = "1"
        self.assertTrue(matches(b"https://localhost:8080"))
        self.assertFalse(matches(b"http://localhost:8080"))

    @patch("app.api.v1.ssh.connect")
    @patch("app.api.v1.ssh.current_user")
    @patch("app.api.v1.ssh.read_profile")
    def test_terminal_rechecks_role_revision_and_test(self, read, current, db):
        revision = uuid4()
        read.return_value = dict(ip="10.0.1.2", address="10.0.1.2", revision=revision,
                                 lifecycle="使用中", verified_at=None)
        for user in (None, {"role": "viewer"}, {"role": "admin", "id": 1}):
            current.return_value = user
            with self.assertRaises(HTTPException):
                authorize(MagicMock(), 1, revision, True)
        read.return_value["verified_at"] = True
        self.assertEqual(authorize(MagicMock(), 1, revision, True)[0], 1)
        with self.assertRaises(HTTPException):
            authorize(MagicMock(), 1, uuid4(), True)
