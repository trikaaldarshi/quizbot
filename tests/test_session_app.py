# Created by @shuklaji

import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

import pytest
import uvloop

pytest.importorskip("cryptography")
pytest.importorskip("aiohttp")

from aiohttp import web
from cryptography.fernet import Fernet

from handlers.session_app import SessionImporter, SessionVault, verified_owner

TOKEN = "test-bot-token"


def signed_fields(owner=7, timestamp=None):
    fields = {
        "auth_date": str(int(time.time()) if timestamp is None else timestamp),
        "user": json.dumps({"id": owner}),
    }
    secret = hmac.digest(b"WebAppData", TOKEN.encode(), "sha256")
    payload = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    fields["hash"] = hmac.digest(secret, payload.encode(), "sha256").hex()
    return fields


def test_init_data_requires_current_owner_and_signature():
    now = int(time.time())
    data = signed_fields(timestamp=now)
    assert verified_owner(urlencode(data), TOKEN, 7, now)
    assert not verified_owner(urlencode(data), TOKEN, 8, now)
    assert not verified_owner(urlencode(data), TOKEN, 7, now + 301)
    assert not verified_owner(urlencode({**data, "user": '{"id":8}'}), TOKEN, 8, now)


def test_import_checks_origin_and_replay_and_encrypts_session(tmp_path):
    async def scenario():
        vault = SessionVault(tmp_path, Fernet.generate_key())
        activate = AsyncMock()
        importer = SessionImporter(TOKEN, 7, "https://setup.example/session/", vault, None, activate)
        candidate = SimpleNamespace(session=SimpleNamespace(save=lambda: "validated-session"))
        importer.validate_session = AsyncMock(return_value=candidate)
        fields = signed_fields()
        request = SimpleNamespace(headers={"Origin": "https://outside.example"},
                                  content_type="application/json", json=AsyncMock(return_value={
                                      "initData": urlencode(fields), "session": "x" * 353,
                                  }))
        with pytest.raises(web.HTTPForbidden):
            await importer.import_session(request)
        importer.validate_session.assert_not_awaited()
        request.headers["Origin"] = "https://setup.example"
        assert (await importer.import_session(request)).status == 200
        assert vault.load() == "validated-session"
        assert b"validated-session" not in vault.path.read_bytes()
        assert vault.path.stat().st_mode & 0o777 == 0o600
        activate.assert_awaited_once_with(candidate)
        request.json.return_value["initData"] = urlencode(list(reversed(fields.items())))
        assert (await importer.import_session(request)).status == 409

    uvloop.run(scenario())


def test_import_rejects_wrong_account_and_uses_telegram_dc_address():
    from telethon.crypto import AuthKey
    from telethon.sessions import StringSession

    async def scenario():
        session = StringSession()
        session.set_dc(2, "127.0.0.1", 1234)
        session.auth_key = AuthKey(b"x" * 256)
        option = SimpleNamespace(id=2, ipv6=False, media_only=False, cdn=False, tcpo_only=False,
                                 secret=None, ip_address="149.154.167.51", port=443)
        config = SimpleNamespace(test_mode=False, dc_options=[option])

        class Discovery:
            connect = disconnect = AsyncMock()

            async def __call__(self, request):
                return config

        candidate = SimpleNamespace(connect=AsyncMock(), disconnect=AsyncMock(),
                                    get_me=AsyncMock(return_value=SimpleNamespace(id=8, bot=False)))

        def factory(argument):
            if isinstance(argument, StringSession):
                assert argument.server_address == option.ip_address
                assert argument.port == option.port
                return candidate
            return Discovery()

        importer = SessionImporter(TOKEN, 7, "https://setup.example/session/", None, factory, None)
        with pytest.raises(ValueError, match="configured owner"):
            await importer.validate_session(session.save())
        candidate.disconnect.assert_awaited_once()

    uvloop.run(scenario())
