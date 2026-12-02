# Created by @shuklaji

"""Owner-only Telegram Mini App for importing an existing Telethon session."""

import asyncio
import hashlib
import hmac
import json
import os
import tempfile
import time
from urllib.parse import parse_qsl, urlsplit

from aiohttp import web
from cryptography.fernet import Fernet
from telethon import functions
from telethon.sessions import MemorySession, StringSession


def verified_owner(init_data, token, owner, now):
    fields = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True, max_num_fields=30)
    values = dict(fields)
    if len(values) != len(fields):
        return False
    supplied = values.pop("hash", "")
    if len(supplied) != 64 or not supplied.isascii():
        return False
    key = hmac.digest(b"WebAppData", token.encode(), "sha256")
    payload = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    signature = hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, supplied):
        return False
    age = now - int(values["auth_date"])
    return -30 <= age <= 300 and json.loads(values["user"])["id"] == owner


class SessionVault:
    def __init__(self, directory, key):
        self.path = directory / "telegram.session.enc"
        self.cipher = Fernet(key)

    def load(self):
        if self.path.is_file():
            return self.cipher.decrypt(self.path.read_bytes()).decode("ascii")
        return None

    def save(self, value):
        fd, name = tempfile.mkstemp(dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(self.cipher.encrypt(value.encode("ascii")))
                file.flush()
                os.fsync(file.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)


class SessionImporter:
    def __init__(self, bot_token, owner, public_url, vault, client_factory, activate):
        parsed = urlsplit(public_url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.path != "/session/" or parsed.query or parsed.fragment):
            raise ValueError("MINI_APP_URL must be an HTTPS URL ending in /session/")
        self.origin = f"https://{parsed.netloc}"
        self.token = bot_token
        self.owner = owner
        self.vault = vault
        self.client_factory = client_factory
        self.activate = activate
        self.lock = asyncio.Lock()
        self.used = {}

    async def validate_session(self, value):
        session = StringSession(value)
        if not session.auth_key:
            raise ValueError("Missing session key")
        # A session string includes an untrusted address. Resolve its data center
        # through Telegram before allowing any network connection with that key.
        discovery = self.client_factory(MemorySession())
        try:
            await discovery.connect()
            config = await discovery(functions.help.GetConfigRequest())
        finally:
            await discovery.disconnect()
        if config.test_mode:
            raise ValueError("Expected production Telegram data centers")
        option = next((item for item in config.dc_options
                       if item.id == session.dc_id and not item.ipv6 and not item.media_only
                       and not item.cdn and not item.tcpo_only and not item.secret), None)
        if option is None:
            raise ValueError("Unsupported data center")
        session.set_dc(option.id, option.ip_address, option.port)
        candidate = self.client_factory(session)
        try:
            await candidate.connect()
            user = await candidate.get_me()
            if not user or user.bot or user.id != self.owner:
                raise ValueError("Session is not authorized for the configured owner")
            return candidate
        except BaseException:
            await candidate.disconnect()
            raise

    async def import_session(self, request):
        if request.headers.get("Origin") != self.origin or request.content_type != "application/json":
            raise web.HTTPForbidden()
        try:
            payload = await request.json()
            init_data, value = payload["initData"], payload["session"]
            if not isinstance(init_data, str) or len(init_data) > 8192:
                raise ValueError
            allowed = verified_owner(init_data, self.token, self.owner, time.time())
        except (ValueError, TypeError, KeyError):
            raise web.HTTPForbidden() from None
        if not allowed:
            raise web.HTTPForbidden()
        if not isinstance(value, str) or not 300 <= len(value) <= 400 or not value.isascii():
            return web.json_response({"message": "Enter a valid Telethon session string."}, status=400)
        if self.lock.locked():
            return web.json_response({"message": "An import is already in progress."}, status=409)
        replay_key = dict(parse_qsl(init_data))["hash"]
        async with self.lock:
            now = time.time()
            self.used = {key: until for key, until in self.used.items() if until > now}
            if replay_key in self.used:
                return web.json_response({"message": "Reopen Import Session to try again."}, status=409)
            self.used[replay_key] = now + 330
            candidate = None
            try:
                async with asyncio.timeout(20):
                    candidate = await self.validate_session(value)
                self.vault.save(candidate.session.save())
                await self.activate(candidate)
            except (Exception, asyncio.CancelledError) as exc:
                if candidate is not None:
                    await candidate.disconnect()
                if isinstance(exc, asyncio.CancelledError):
                    raise
                return web.json_response({"message": "Import failed. Reopen the form and check the session."},
                                         status=400)
        return web.json_response({"message": "Connected. Return to the control panel."})

    async def start(self, port):
        app = web.Application(client_max_size=12 * 1024)
        app.router.add_get("/session/", page)
        app.router.add_get("/session/app.js", script)
        app.router.add_post("/session/import", self.import_session)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", port).start()
        except BaseException:
            await runner.cleanup()
            raise
        return runner


HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; script-src 'self' https://telegram.org; "
                               "connect-src 'self'; style-src 'unsafe-inline'; "
                               "base-uri 'none'; form-action 'none'",
}


async def page(request):
    return web.Response(content_type="text/html", headers=HEADERS, text="""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quizbot · Import Session</title>
<style>
body { font: 1rem system-ui; max-width: 34rem; margin: 2rem auto; padding: 0 1rem;
color: var(--tg-theme-text-color,#172338); background: var(--tg-theme-bg-color,#fff); }
input,button { box-sizing: border-box; display: block; width: 100%; font: inherit; padding: .75rem;
margin: .75rem 0; } button { color:#fff; background:#1864ab; border:0; border-radius:.5rem; }
</style>
<script defer src="https://telegram.org/js/telegram-web-app.js"></script>
<script defer src="app.js"></script>
<main><h1>Import Session</h1><p>Connect the Quizbot owner’s existing Telethon session.</p>
<form id="setup" autocomplete="off"><label for="session">Session string</label>
<input id="session" type="password" autocomplete="off" spellcheck="false" maxlength="400" required>
<button id="connect" disabled>Connect</button></form><p id="result" role="status"></p></main></html>""")


async def script(request):
    return web.Response(content_type="application/javascript", headers=HEADERS, text="""
const app = window.Telegram?.WebApp;
const form = document.querySelector('#setup');
const field = document.querySelector('#session');
const button = document.querySelector('#connect');
const result = document.querySelector('#result');
if (!app?.initData) {
  result.textContent = 'Open this form from Quizbot’s private Telegram chat.';
} else {
  app.ready();
  button.disabled = false;
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    button.disabled = true;
    result.textContent = 'Connecting…';
    const body = JSON.stringify({initData: app.initData, session: field.value.trim()});
    field.value = '';
    try {
      const response = await fetch('import', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body, cache: 'no-store'
      });
      result.textContent = response.status === 403
        ? 'Access denied or expired. Reopen the form from Quizbot.'
        : (await response.json()).message;
    } catch {
      result.textContent = 'Network error. Reopen the form from Quizbot.';
    }
  });
}
""")
