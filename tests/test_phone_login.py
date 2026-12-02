# Created by @shuklaji

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import uvloop
from telethon.errors import SessionPasswordNeededError

from handlers.phone_login import PhoneLogin


def test_spaced_code_and_password_save_only_session():
    async def scenario():
        client = SimpleNamespace(
            connect=AsyncMock(), disconnect=AsyncMock(),
            send_code_request=AsyncMock(return_value=SimpleNamespace(phone_code_hash="hash")),
            sign_in=AsyncMock(side_effect=[SessionPasswordNeededError(None),
                                          SimpleNamespace(id=7, bot=False)]),
            session=SimpleNamespace(save=lambda: "session-only"),
        )
        vault, activate = Mock(), AsyncMock()
        login = PhoneLogin(7, lambda session: client, vault, activate)
        await login.begin()
        await login.submit("+919876543210")
        await login.submit("1 2 3 4 5")
        assert login.stage == "password"
        client.sign_in.assert_awaited_with("+919876543210", "12345", phone_code_hash="hash")
        await login.submit("secret-password")
        vault.save.assert_called_once_with("session-only")
        activate.assert_awaited_once_with(client)
        assert login.stage is None
        assert login.phone is None
        client.disconnect.assert_not_awaited()

    uvloop.run(scenario())


def test_wrong_account_rejected_and_cancel_clears():
    async def scenario():
        client = SimpleNamespace(
            connect=AsyncMock(), disconnect=AsyncMock(), log_out=AsyncMock(),
            send_code_request=AsyncMock(return_value=SimpleNamespace(phone_code_hash="hash")),
            sign_in=AsyncMock(return_value=SimpleNamespace(id=8, bot=False)),
        )
        vault, activate = Mock(), AsyncMock()
        login = PhoneLogin(7, lambda session: client, vault, activate)
        await login.begin()
        await login.submit("+919876543210")
        await login.submit("1 2 3 4 5")
        client.log_out.assert_awaited_once()
        vault.save.assert_not_called()
        activate.assert_not_awaited()
        await login.begin()
        await login.cancel()
        assert login.stage is None

    uvloop.run(scenario())


def test_failed_code_retries_are_bounded():
    from telethon.errors import PhoneCodeInvalidError

    async def scenario():
        client = SimpleNamespace(
            connect=AsyncMock(), disconnect=AsyncMock(),
            send_code_request=AsyncMock(return_value=SimpleNamespace(phone_code_hash="hash")),
            sign_in=AsyncMock(side_effect=PhoneCodeInvalidError(None)),
        )
        login = PhoneLogin(7, lambda session: client, Mock(), AsyncMock())
        await login.begin()
        await login.submit("+919876543210")
        for _ in range(3):
            await login.submit("1 2 3 4 5")
        assert login.client is None and login.stage is None
        client.disconnect.assert_awaited_once()

    uvloop.run(scenario())


def test_send_code_failure_displays_safe_diagnostic():
    from telethon.errors import ApiIdInvalidError

    async def scenario():
        client = SimpleNamespace(connect=AsyncMock(), disconnect=AsyncMock(),
                                 send_code_request=AsyncMock(side_effect=ApiIdInvalidError(None)))
        login = PhoneLogin(7, lambda session: client, Mock(), AsyncMock())
        await login.begin()
        result = await login.submit("+919876543210")
        assert "API_ID or API_HASH" in result
        assert "9876543210" not in result
        assert login.stage is None
        client.disconnect.assert_awaited_once()

    uvloop.run(scenario())


def test_number_requests_code_and_explains_telegram_app_delivery():
    from telethon.tl.types.auth import SentCode
    from telethon.tl.types.auth import SentCodeTypeApp

    async def scenario():
        client = SimpleNamespace(
            connect=AsyncMock(), disconnect=AsyncMock(),
            send_code_request=AsyncMock(return_value=SentCode(
                type=SentCodeTypeApp(length=5), phone_code_hash="challenge")),
        )
        login = PhoneLogin(7, lambda session: client, Mock(), AsyncMock())
        await login.begin()
        result = await login.submit("+91 98765 43210")
        assert login.stage == "code"
        assert login.code_hash == "challenge"
        assert "Telegram service chat" in result
        client.send_code_request.assert_awaited_once_with("+919876543210")
        await login.cancel()

    uvloop.run(scenario())
