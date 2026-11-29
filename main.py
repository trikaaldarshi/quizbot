import argparse
import asyncio
import logging
import os
import signal

import uvloop
from telethon import TelegramClient, events

from config import Config
from core.listener import Listener
from core.metrics import EventLog
from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.commands import Commands


async def run(config, login):
    os.umask(0o077)
    config.state.mkdir(mode=0o700, parents=True, exist_ok=True)
    client = TelegramClient(str(config.state / "telegram"), config.api_id, config.api_hash,
                            connection_retries=5, request_retries=0, flood_sleep_threshold=0,
                            raise_last_call_error=True)
    log = EventLog((config.api_hash,))
    try:
        if login:
            await client.start()
            print("Telegram session authenticated.")
            return
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError("Authenticate first with python main.py --login")
        account = await client.get_me()
        if account.bot:
            raise RuntimeError("A Telegram user session is required")
        storage = Storage(config.state / "quizbot.sqlite3")
        banks = await asyncio.to_thread(BankManager, storage)
        listener = Listener(client, storage, banks, log, config.max_age)
        commands = Commands(client, account.id, listener, banks, storage, log)

        async def on_new(event):
            if event.chat_id == account.id:
                await commands.handle(event)
            elif event.is_group:
                await on_group(event)

        async def on_group(event):
            if event.is_group:
                try:
                    await listener.handle(event)
                except Exception as exc:
                    log.event("event_error", error_type=type(exc).__name__)

        client.add_event_handler(on_new, events.NewMessage())
        client.add_event_handler(on_group, events.MessageEdited())
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(client.disconnect()))
        log.event("ready", mode="stopped")
        await client.run_until_disconnected()
    except Exception as exc:
        log.event("service_error", error_type=type(exc).__name__)
        if isinstance(exc, RuntimeError):
            log.event("service_action", detail=str(exc))
        raise SystemExit(1) from None
    finally:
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
