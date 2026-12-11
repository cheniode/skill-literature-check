"""API-key handling: storage location, request-on-behalf responses (mocked, no network, no email sent)."""
import io
import json
import os
import stat
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import _base  # noqa: F401
import lc_common
import lc_onboard


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code, body):
    return urllib.error.HTTPError("https://api.openalex.org/api-keys", code, "x", {}, io.BytesIO(json.dumps(body).encode()))


class TestKeys(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="litcheck_key_"))
        self.p = mock.patch.object(lc_common, "skill_key_path", return_value=self.dir / "config" / "openalex.json")
        self.p.start()
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop("OPENALEX_API_KEY", None)

    def tearDown(self):
        self.p.stop()
        self.env.stop()

    def test_saved_in_skill_folder_private_and_gitignored(self):
        path = lc_common.save_key("abc123", status="active")
        self.assertEqual(path, self.dir / "config" / "openalex.json")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertTrue((path.parent / ".gitignore").exists())
        self.assertEqual(lc_common.openalex_key_info(), ("abc123", str(path)))

    def test_env_var_wins(self):
        lc_common.save_key("fromfile")
        os.environ["OPENALEX_API_KEY"] = "fromenv"
        self.assertEqual(lc_common.openalex_key(), "fromenv")

    def test_request_success_saves_pending_key(self):
        body = {"api_key": "newkey", "status": "pending_activation", "email": "x@uni.example"}
        with mock.patch("urllib.request.urlopen", return_value=FakeResp(json.dumps(body).encode())):
            ok, msg = lc_onboard.request_key("x@uni.example")
        self.assertTrue(ok)
        self.assertIn("activate your openalex api key", msg.lower())
        saved = json.loads((self.dir / "config" / "openalex.json").read_text())
        self.assertEqual((saved["api_key"], saved["status"]), ("newkey", "pending_activation"))

    def test_existing_agent_key(self):
        with mock.patch("urllib.request.urlopen", side_effect=http_error(409, {"code": "agent_key_exists"})):
            ok, msg = lc_onboard.request_key("x@uni.example")
        self.assertFalse(ok)
        self.assertIn("Revoke", msg)
        self.assertIn("openalex.json", msg)

    def test_activation_pending(self):
        with mock.patch("urllib.request.urlopen", side_effect=http_error(409, {"code": "activation_pending"})):
            ok, msg = lc_onboard.request_key("x@uni.example")
        self.assertFalse(ok)
        self.assertIn("waiting for activation", msg)

    def test_rate_limited_gives_manual_instructions(self):
        with mock.patch("urllib.request.urlopen", side_effect=http_error(429, {"code": "rate_limit_address"})):
            ok, msg = lc_onboard.request_key("x@uni.example")
        self.assertFalse(ok)
        self.assertIn("openalex.org/settings/api", msg)


if __name__ == "__main__":
    unittest.main()
