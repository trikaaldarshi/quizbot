# Created by @shuklaji

import asyncio
import re
import time

from telethon.errors import (
    FloodWaitError, PasswordHashInvalidError, PhoneCodeExpiredError,
    PhoneCodeInvalidError, SessionPasswordNeededError,
)
from telethon.sessions import StringSession


class PhoneLogin:
    """One short-lived owner login attempt, holding credentials only in memory."""

    def __init__(self, owner, factory, vault, activate, *, lock=None):
        self.owner = owner
        self.factory = factory
        self.vault = vault
        self.activate = activate
        self.lock = lock if lock is not None else asyncio.Lock()
        self.client = None
        self.stage = None
        self.phone = None
        self.code_hash = None
        self.attempts = 0
        self.blocked_until = 0
        self.timer = None

    async def clear(self):
        timer, self.timer = self.timer, None
        if timer and timer is not asyncio.current_task():
            timer.cancel()
        client, self.client = self.client, None
        self.stage = self.phone = self.code_hash = None
        self.attempts = 0
        if client:
            await client.disconnect()

    async def expire(self):
        await asyncio.sleep(300)
        async with self.lock:
            await self.clear()

    async def begin(self):
        async with self.lock:
            await self.clear()
            if time.monotonic() < self.blocked_until:
                return "Telegram requested a wait. Try again later."
            self.stage = "phone"
            self.timer = asyncio.create_task(self.expire())
            return "Send your phone number with country code, for example +919876543210."

    async def cancel(self):
        async with self.lock:
            await self.clear()

    async def submit(self, value):
        if value.lstrip().startswith("/"):
            return "Use the bot menu to run commands."
        async with self.lock:
            if self.stage is None:
                return "Login expired. Tap Login by Phone to restart."
            try:
                async with asyncio.timeout(30):
                    return await self.advance(value)
            except SessionPasswordNeededError:
                self.stage = "password"
                return "Two-step verification is enabled. Send your Telegram 2FA password."
            except (PhoneCodeInvalidError, PasswordHashInvalidError):
                self.attempts += 1
                if self.attempts >= 3:
                    await self.clear()
                    return "Too many incorrect attempts. Restart login."
                return "Incorrect code or password. Try again."
            except PhoneCodeExpiredError:
                await self.clear()
                return "Telegram code expired. Restart login."
            except FloodWaitError as exc:
                self.blocked_until = time.monotonic() + exc.seconds
                await self.clear()
                return f"Telegram requested a wait of {exc.seconds} seconds."
            except (Exception, asyncio.CancelledError) as exc:
                await self.clear()
                if isinstance(exc, asyncio.CancelledError):
                    raise
                reasons = {
                    "ApiIdInvalidError": "API_ID or API_HASH is invalid. Correct the VPS configuration.",
                    "PhoneNumberInvalidError": "Telegram rejected the phone number. Include the country code.",
                    "PhoneNumberBannedError": "Telegram reports this phone number is banned.",
                    "AuthRestartError": "Telegram requested a fresh login attempt.",
                    "TimeoutError": "Telegram did not respond within 30 seconds. Check the VPS connection and retry.",
                    "ConnectionError": "The VPS could not connect to Telegram. Retry login.",
                    "OSError": "A VPS network or storage operation failed.",
                }
                name = type(exc).__name__
                return reasons.get(name, f"Login failed ({name}). Restart login or report this error name.")

    async def advance(self, value):
        if self.stage == "phone":
            phone = re.sub(r"[ ()-]", "", value)
            if not re.fullmatch(r"\+[1-9][0-9]{6,14}", phone):
                return "Enter the phone number with + and country code."
            self.client = self.factory(StringSession())
            await self.client.connect()
            sent = await self.client.send_code_request(phone)
            code_hash = getattr(sent, "phone_code_hash", None)
            if not isinstance(code_hash, str) or not code_hash:
                await self.clear()
                return "Telegram did not issue an OTP challenge. Restart login."
            self.phone, self.code_hash = phone, code_hash
            self.stage = "code"
            delivery = type(getattr(sent, "type", None)).__name__
            locations = {
                "SentCodeTypeApp": "Check the Telegram service chat in your already logged-in app.",
                "SentCodeTypeSms": "Check your SMS messages.",
                "SentCodeTypeCall": "Telegram will deliver the code by phone call.",
                "SentCodeTypeFlashCall": "Follow Telegram's flash-call verification instructions.",
                "SentCodeTypeEmailCode": "Check the email address associated with Telegram.",
            }
            hint = locations.get(delivery, "Check the delivery channel indicated by Telegram.")
            return f"Telegram issued a login code. {hint} Send it here as 1 2 3 4 5."
        if self.stage == "code":
            code = re.sub(r"\s", "", value)
            if not re.fullmatch(r"[0-9]{5,8}", code):
                return "Enter the numeric code, for example 1 2 3 4 5."
            user = await self.client.sign_in(self.phone, code, phone_code_hash=self.code_hash)
        else:
            user = await self.client.sign_in(password=value)
        if user is None or user.bot:
            await self.client.log_out()
            await self.clear()
            return "A Telegram user account is required."
        candidate = self.client
        self.vault.save(candidate.session.save())
        await self.activate(candidate)
        self.client = None  # Ownership has transferred to the running engine.
        await self.clear()
        return "Connected. Choose Start Preview or the authorized group-reply mode."
