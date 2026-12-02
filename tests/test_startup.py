# Created by @shuklaji

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import uvloop
from cryptography.fernet import Fernet

import main
from config import Config
from handlers.session_app import SessionVault


def test_fresh_owner_can_open_bot_without_telethon_login(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "not-a-live-token")
    monkeypatch.setenv("OWNER_ID", "7")
    monkeypatch.delenv("MINI_APP_URL", raising=False)
    monkeypatch.delenv("MINI_APP_SESSION_KEY", raising=False)
    created = []
    def factory(session, *args, **kwargs):
        client = SimpleNamespace(connect=AsyncMock(), get_me=AsyncMock(return_value=None),
                                 disconnect=AsyncMock(), add_event_handler=Mock())
        created.append(client)
        return client
    monkeypatch.setattr(main, "TelegramClient", factory)
    from handlers import panel
    async def run_panel(token, commands, manager, url, login):
        assert commands.owner == 7
        assert commands.listener.mode == "stopped"
        assert login.owner == 7
        assert login.vault.path.parent == tmp_path
    monkeypatch.setattr(panel, "run_panel", run_panel)
    uvloop.run(main.run(Config(123, "hash", tmp_path, 30), False))
    assert (tmp_path / "owner.id").read_text() == "7"
    assert (tmp_path / "session.key").stat().st_mode & 0o777 == 0o600
    created[0].disconnect.assert_awaited_once()


def test_bad_encryption_key_fails_without_replacing_saved_session(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "not-a-live-token")
    monkeypatch.setenv("OWNER_ID", "7")
    monkeypatch.delenv("MINI_APP_URL", raising=False)
    monkeypatch.setenv("MINI_APP_SESSION_KEY", Fernet.generate_key().decode())
    vault = SessionVault(tmp_path, Fernet.generate_key())
    vault.save("original-session")
    original = vault.path.read_bytes()
    import pytest
    with pytest.raises(SystemExit):
        uvloop.run(main.run(Config(123, "hash", tmp_path, 30), False))
    assert vault.path.read_bytes() == original
