import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

import yaml
from fastapi import HTTPException
from starlette.requests import Request

from app.web.routes.api import get_config, update_config
from app.web.security import MASKED_PASSWORD, ensure_api_access


def build_request(
    client_host: str,
    token: str | None = None,
    payload: dict | None = None,
) -> Request:
    headers = []
    if token is not None:
        headers.append((b"x-admin-token", token.encode("utf-8")))
    if payload is not None:
        headers.append((b"content-type", b"application/json"))

    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    sent = False

    async def receive() -> dict:
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST" if payload is not None else "GET",
        "path": "/api/config",
        "headers": headers,
        "query_string": b"",
        "client": (client_host, 12345),
        "server": ("testserver", 80),
        "scheme": "http",
        "root_path": "",
        "http_version": "1.1",
    }
    return Request(scope, receive=receive)


class ApiSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._old_cwd = os.getcwd()
        self._tmpdir = tempfile.TemporaryDirectory()
        os.chdir(self._tmpdir.name)

        self._config_path = Path("config.yaml")
        self._config_path.write_text(
            """
serial:
  port: /dev/ttyUSB0
  baudrate: 115200
ntrip:
  host: caster.example.com
  port: 2101
  mountpoint: RTCM32
  username: demo
  password: super-secret
""".strip(),
            encoding="utf-8",
        )

        self._old_token = os.environ.get("NANORKT_ADMIN_TOKEN")
        os.environ.pop("NANORKT_ADMIN_TOKEN", None)

    def tearDown(self) -> None:
        if self._old_token is None:
            os.environ.pop("NANORKT_ADMIN_TOKEN", None)
        else:
            os.environ["NANORKT_ADMIN_TOKEN"] = self._old_token

        os.chdir(self._old_cwd)
        self._tmpdir.cleanup()

    def test_get_config_masks_password(self) -> None:
        result = asyncio.run(get_config(build_request("127.0.0.1")))
        self.assertEqual(result["ntrip"]["password"], MASKED_PASSWORD)

    def test_empty_password_update_does_not_overwrite_secret(self) -> None:
        response = asyncio.run(
            update_config(build_request("127.0.0.1", payload={"ntrip": {"password": ""}}))
        )
        self.assertEqual(response.status_code, 200)

        saved = yaml.safe_load(self._config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["ntrip"]["password"], "super-secret")

    def test_remote_request_requires_valid_token(self) -> None:
        os.environ["NANORKT_ADMIN_TOKEN"] = "expected-token"

        with self.assertRaises(HTTPException) as context:
            ensure_api_access(build_request("198.51.100.9"))

        self.assertEqual(context.exception.status_code, 403)

    def test_remote_request_with_valid_token_is_allowed(self) -> None:
        os.environ["NANORKT_ADMIN_TOKEN"] = "expected-token"
        ensure_api_access(build_request("198.51.100.9", token="expected-token"))


if __name__ == "__main__":
    unittest.main()
