# Created by @shuklaji

import argparse
import asyncio
import logging
import os
import signal

import uvloop
from telethon import TelegramClient, events
from telethon.sessions import StringSession

from config import Config
from core.listener import Listener
from core.metrics import EventLog
from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.commands import Commands


async def run(config, login):
    os.umask(0o077)
    config.state.mkdir(mode=0o700, parents=True, exist_ok=True)

    def make_client(session):
        return TelegramClient(session, config.api_id, config.api_hash,
                              connection_retries=5, request_retries=0, flood_sleep_threshold=0,
                              raise_last_call_error=True)

    panel_token = os.environ.get("BOT_TOKEN") or os.environ.get("QUIZBOT_PANEL_TOKEN", "")
    client = None
    validation_task = None
    panel_task = stop_task = phone_login = None
    env_session = os.environ.get("STRING_SESSION", "").strip()
    log = EventLog((config.api_hash, panel_token, env_session))
    try:
        if login:
            client = make_client(str(config.state / "telegram"))
            await client.start()
            from cryptography.fernet import Fernet
            from handlers.session_vault import SessionVault

            key = os.environ.get("MINI_APP_SESSION_KEY", "")
            key_path = config.state / "session.key"
            if not key:
                if not key_path.exists():
                    descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(descriptor, "wb") as file:
                        file.write(Fernet.generate_key())
                key = key_path.read_bytes()
            account = await client.get_me()
            expected = os.environ.get("OWNER_ID") or os.environ.get("MINI_APP_OWNER_ID")
            SessionVault(config.state, key).save(StringSession.save(client.session))
            (config.state / "owner.id").write_text(str(expected or account.id))
            print("Telegram session authenticated and encrypted session updated.")
            return
        if not panel_token:
            raise RuntimeError("Set BOT_TOKEN to enable the required control bot")
        from handlers.panel import run_panel

        vault = None
        owner_path = config.state / "owner.id"
        owner = int(os.environ.get("OWNER_ID") or os.environ.get("MINI_APP_OWNER_ID", "0")) or None
        if owner is None and owner_path.exists():
            owner = int(owner_path.read_text())
        session = str(config.state / "telegram")
        if owner:
            from handlers.session_vault import SessionVault

            key = os.environ.get("MINI_APP_SESSION_KEY", "")
            if not key:
                from cryptography.fernet import Fernet

                key_path = config.state / "session.key"
                if not key_path.exists():
                    descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(descriptor, "wb") as file:
                        file.write(Fernet.generate_key())
                key = key_path.read_bytes()
            if owner is None or not 0 < owner < 2**52:
                raise RuntimeError("Set OWNER_ID to your numeric Telegram user ID")
            vault = SessionVault(config.state, key)
            if not env_session and (imported := vault.load()):
                session = StringSession(imported)
        if env_session:
            try:
                session = StringSession(env_session)
                if session.auth_key is None:
                    raise ValueError("Missing authorization key")
            except Exception:
                raise RuntimeError("STRING_SESSION must be a valid Telethon session string") from None
        client = make_client(session)
        try:
            async with asyncio.timeout(15):
                await client.connect()
                account = await client.get_me()
        except Exception as exc:
            if not owner:
                raise
            account = None
            log.event("session_unavailable", error_type=type(exc).__name__)
        if account and account.bot:
            raise RuntimeError("The configured session must be a Telegram user account")
        if not account and not owner:
            raise RuntimeError("Set OWNER_ID to your numeric Telegram ID for first-time bot login")
        owner = owner or account.id
        if vault is None:
            from cryptography.fernet import Fernet
            from handlers.session_vault import SessionVault

            key_path = config.state / "session.key"
            if not key_path.exists():
                descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as file:
                    file.write(Fernet.generate_key())
            vault = SessionVault(config.state, key_path.read_bytes())
        if env_session and account:
            vault.save(StringSession.save(client.session))
        owner_path.write_text(str(owner))
        storage = Storage(config.state / "quizbot.sqlite3")
        banks = await asyncio.to_thread(BankManager, storage)
        listener = Listener(client, storage, banks, log, config.max_age)
        commands = Commands(client, owner, listener, banks, storage, log)
        commands.session_ready = account is not None

        async def on_group(event):
            if event.is_group:
                try:
                    await listener.handle(event)
                except Exception as exc:
                    log.event("event_error", error_type=type(exc).__name__)

        async def on_saved(event):
            if not event.out or event.chat_id != (await event.client.get_me()).id:
                return
            if not (event.raw_text or "").startswith("/addcsv"):
                return
            from handlers.csv_import import parse_csv
            document = event.message if event.document else await event.get_reply_message()
            if document is None or not document.document:
                await event.reply("Reply to a CSV document with /addcsv, or upload it with /addcsv as caption.")
                return
            if document.document.size > 20 * 1024 * 1024:
                await event.reply("CSV limit is 20 MiB.")
                return
            try:
                content = await event.client.download_media(document, bytes)
                entries = await asyncio.to_thread(parse_csv, content)
                result = await asyncio.to_thread(banks.add, "Saved Messages CSV", entries)
                await event.reply(f"Bank {result[0]} imported. Saved {result[1]}, duplicates {result[2]}, conflicts {result[3]}.")
            except (ValueError, UnicodeError) as exc:
                await event.reply(f"CSV rejected: {exc}")

        def attach(session_client):
            session_client.add_event_handler(on_group, events.NewMessage())
            session_client.add_event_handler(on_saved, events.NewMessage(outgoing=True, pattern=r"^/addcsv(?:\s|$)"))
            session_client.add_event_handler(on_group, events.MessageEdited())

        async def activate(candidate):
            nonlocal client
            await listener.set_monitoring("off")
            previous = client
            attach(candidate)
            listener.validated_groups.clear()
            client = commands.client = listener.client = candidate
            commands.session_ready = True
            try:
                await previous.disconnect()
            except Exception as exc:
                log.event("old_session_disconnect_error", error_type=type(exc).__name__)

        attach(client)
        login_lock = asyncio.Lock()
        from handlers.phone_login import PhoneLogin

        phone_login = PhoneLogin(owner, make_client, vault, activate, lock=login_lock)
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        log.event("ready", mode="stopped")
        manager_url = os.environ.get("QUIZBOT_MANAGER_URL") or f"tg://user?id={owner}"
        panel_task = asyncio.create_task(run_panel(panel_token, commands, manager_url, phone_login))
        if account and listener.saved_mode in {"reply", "test"}:
            mode_to_restore, startup_generation = listener.saved_mode, listener.generation

            async def restore_monitoring():
                if listener.generation != startup_generation:
                    return
                try:
                    await commands.monitor(mode_to_restore, "on")
                except Exception as exc:
                    log.event("monitoring_restore_failed", error_type=type(exc).__name__)

            validation_task = asyncio.create_task(restore_monitoring())
        stop_task = asyncio.create_task(stop.wait())
        wait_for = (panel_task, stop_task)
        done, _ = await asyncio.wait(wait_for, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except Exception as exc:
        log.event("service_error", error_type=type(exc).__name__)
        if isinstance(exc, RuntimeError):
            log.event("service_action", detail=str(exc))
        raise SystemExit(1) from None
    finally:
        tasks = [task for task in (panel_task, stop_task, validation_task) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if phone_login is not None:
            await phone_login.cancel()
        if client is not None:
            await client.disconnect()
        log.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local Telegram quiz engine")
    parser.add_argument("--login", action="store_true", help="Authenticate the Telegram user session")
    arguments = parser.parse_args()
    try:
        settings = Config.from_env()
    except ValueError as exc:
        parser.error(str(exc))
    logging.getLogger("telethon").setLevel(logging.WARNING)
    uvloop.run(run(settings, arguments.login))
