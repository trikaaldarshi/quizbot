# Created by @shuklaji

from io import BytesIO
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import uvloop

pytest.importorskip("aiogram")

from aiogram.types import InputRichBlockButtons, InputRichBlockTable
from telethon.tl.types import User

from handlers.panel import HOME, MENU, Panel, article


def test_rich_menu_buttons_are_in_the_article():
    content = article("Control Panel", actions=HOME, rows=(("Mode", "Preview"),))
    assert any(isinstance(block, InputRichBlockTable) for block in content.blocks)
    buttons = [button for block in content.blocks if isinstance(block, InputRichBlockButtons)
               for button in block.buttons]
    assert len(buttons) == len(HOME)
    assert buttons[0].style == "success"
    assert buttons[1].style == "danger"
    assert buttons[0].text[0].custom_emoji_id == MENU["preview"][2]


def test_panel_owner_controls_and_confirmation():
    async def scenario():
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)),
                              edit_message_text=AsyncMock())
        client = SimpleNamespace(get_entity=AsyncMock(return_value=User(id=42)))
        commands = SimpleNamespace(owner=7, execute=AsyncMock(return_value="OK"), client=client,
                                   listener=SimpleNamespace(hosts={-100: {1}}))
        panel = Panel(bot, commands, "tg://user?id=7")
        incoming = SimpleNamespace(chat=SimpleNamespace(type="private", id=8),
                                   from_user=SimpleNamespace(id=8), text="/start")
        await panel.on_message(incoming)
        assert bot.send_rich_message.await_args.kwargs["chat_id"] == 8
        commands.execute.assert_not_awaited()
        incoming.chat.id = incoming.from_user.id = 7
        await panel.on_message(incoming)
        await panel.navigate("preview")
        assert bot.send_rich_message.await_count == 2
        assert "rich_message" in bot.edit_message_text.await_args.kwargs
        commands.execute.assert_awaited_with("/start", "")
        await panel.navigate("add_host")
        await panel.submit("add_host", "-100 @example")
        assert panel.pending == ("/addadmin", "-100 42")
        await panel.navigate("confirm")
        commands.execute.assert_awaited_with("/addadmin", "-100 42")
        await panel.navigate("reply")
        await panel.submit("reply", "-100")
        await panel.navigate("cancel")
        commands.execute.assert_awaited_with("/addadmin", "-100 42")

    uvloop.run(scenario())


def test_panel_csv_uses_existing_importer():
    async def scenario():
        bot = SimpleNamespace(download=AsyncMock(return_value=BytesIO(b"question,answer\nQ,A\n")),
                              send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)),
                              edit_message_text=AsyncMock())
        commands = SimpleNamespace(owner=7, banks=SimpleNamespace(add=Mock(return_value=(1, 1, 0, []))))
        panel = Panel(bot, commands, "tg://user?id=7")
        doc = SimpleNamespace(file_name="bank.csv", file_size=20)
        await panel.import_csv(SimpleNamespace(document=doc,
                                                       chat=SimpleNamespace(type="private", id=7),
                                                       from_user=SimpleNamespace(id=7)))
        name, entries = commands.banks.add.call_args.args
        assert name == "bank.csv"
        assert entries[0].answer == "A"
        doc.file_name = "saved.session"
        with pytest.raises(ValueError):
            await panel.import_csv(SimpleNamespace(document=doc,
                                                       chat=SimpleNamespace(type="private", id=7),
                                                       from_user=SimpleNamespace(id=7)))
        assert bot.download.await_count == 1

    uvloop.run(scenario())


def test_existing_panel_submenu_icons_and_styles():
    from handlers.panel import SCREENS, rich_button

    for _, actions in SCREENS.values():
        for action in actions:
            assert rich_button(action).callback_data == f"qb:{action}"
    assert rich_button("logs").text[0].custom_emoji_id == "5312445916005826522"
    assert rich_button("refresh_health").text[0].custom_emoji_id == "6217268849507573473"
    assert rich_button("add_host").style == "success"
    assert rich_button("delete_bank").style == "danger"
    assert rich_button("home").style == "link"


def test_start_article_credits_creator_in_telegram_quote():
    from aiogram.types import InputRichBlockBlockQuotation

    panel = Panel(Mock(), SimpleNamespace(owner=7), None)
    panel.bot.send_rich_message = AsyncMock(return_value=SimpleNamespace(message_id=1))
    uvloop.run(panel.navigate("home"))
    content = panel.bot.send_rich_message.await_args.kwargs["rich_message"]
    quote, = [block for block in content.blocks if isinstance(block, InputRichBlockBlockQuotation)]
    assert quote.blocks[0].text[1].url == "https://t.me/shuklaji"

def test_private_preview_updates_only_the_owner_article():
    async def scenario():
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)),
                              edit_message_text=AsyncMock())
        listener = SimpleNamespace(mode="preview", generation=3)
        panel = Panel(bot, SimpleNamespace(owner=7, listener=listener), None)
        await panel.navigate("home")
        await panel.publish_preview("Prize answer", 3)
        assert bot.edit_message_text.await_args.kwargs["chat_id"] == 7
        content = bot.edit_message_text.await_args.kwargs["rich_message"]
        assert any(getattr(block, "text", "") == "Prize answer" for block in content.blocks)
        await panel.navigate("csv")
        edits = bot.edit_message_text.await_count
        await panel.publish_preview("Another answer", 3)
        assert bot.edit_message_text.await_count == edits
        listener.mode = "stopped"
        await panel.publish_preview("Stale answer", 3)
        assert panel.latest_preview == "Another answer"

    uvloop.run(scenario())


def test_sudo_grant_revoke_and_persistence(tmp_path):
    from database.storage import Storage
    from handlers.panel import PanelRouter

    async def scenario():
        path = tmp_path / "quiz.sqlite3"
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)),
                              edit_message_text=AsyncMock())
        commands = SimpleNamespace(owner=7, storage=Storage(path), execute=AsyncMock())
        router = PanelRouter(bot, commands, None)

        async def message(user_id, text):
            await router.message(SimpleNamespace(chat=SimpleNamespace(type="private", id=user_id),
                                                 from_user=SimpleNamespace(id=user_id), text=text))

        await message(8, "/addsudo 9")
        assert not commands.storage.sudo_users()
        await message(7, "/addsudo 8")
        assert Storage(path).sudo_users() == {8}
        await message(8, "/start")
        panel = router.operators[8]
        assert bot.send_rich_message.await_args.kwargs["chat_id"] == 8
        await message(8, "/addsudo 9")
        assert commands.storage.sudo_users() == {8}
        await message(7, "/rmsudo 8")
        assert not Storage(path).sudo_users()
        assert router.panel_for(8) is router.owner
        assert not panel.has_access(8)

    uvloop.run(scenario())


def test_question_format_panel_edit_and_reset():
    from core.listener import DEFAULT_QUESTION_FORMAT

    async def scenario():
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)),
                              edit_message_text=AsyncMock())
        listener = SimpleNamespace(question_format=DEFAULT_QUESTION_FORMAT, set_question_format=Mock())
        panel = Panel(bot, SimpleNamespace(owner=7, listener=listener), None)
        await panel.navigate("set_format")
        assert panel.input_mode == "set_format"
        await panel.submit("set_format", "Question {n}:")
        listener.set_question_format.assert_called_once_with("Question {n}:")
        assert panel.input_mode is None
        await panel.navigate("reset_format")
        listener.set_question_format.assert_called_with(DEFAULT_QUESTION_FORMAT)

    uvloop.run(scenario())


def test_owner_phone_input_deleted_before_submission():
    async def scenario():
        bot = SimpleNamespace(delete_message=AsyncMock(),
                              send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)))
        login = SimpleNamespace(begin=AsyncMock(return_value="Phone"),
                                cancel=AsyncMock(), submit=AsyncMock(return_value="Code"), stage="code")
        panel = Panel(bot, SimpleNamespace(owner=7), None, phone_login=login)
        await panel.navigate("phone_login")
        message = SimpleNamespace(chat=SimpleNamespace(type="private", id=8),
                                  from_user=SimpleNamespace(id=8), text="1 2 3 4 5", message_id=9)
        await panel.on_message(message)
        login.submit.assert_not_awaited()
        message.chat.id = message.from_user.id = 7
        bot.edit_message_text = AsyncMock()
        async def submit(value):
            bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=9)
            return "Code accepted"
        login.submit.side_effect = submit
        await panel.on_message(message)
        login.submit.assert_awaited_once_with("1 2 3 4 5")

    uvloop.run(scenario())


def test_article_preserves_full_answer_text():
    from aiogram.types import InputRichBlockParagraph

    text = "Answer " * 700
    content = article("Answer", text)
    assert "".join(block.text for block in content.blocks
                   if isinstance(block, InputRichBlockParagraph)) == text


def test_emergency_stop_applies_while_panel_lock_is_busy():
    from datetime import UTC, datetime
    from aiogram.types import Chat, Message, User

    async def scenario():
        stopped = asyncio.Event()
        listener = SimpleNamespace(activate=lambda mode: stopped.set())
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)),
                              edit_message_text=AsyncMock())
        panel = Panel(bot, SimpleNamespace(owner=7, listener=listener), None)
        panel.message_id = 1
        await panel.lock.acquire()
        callback = SimpleNamespace(
            message=Message(message_id=1, date=datetime.now(UTC), chat=Chat(id=7, type="private")),
            from_user=User(id=7, is_bot=False, first_name="Owner"),
            data="qb:stop", answer=AsyncMock(),
        )
        task = asyncio.create_task(panel.on_callback(callback))
        await asyncio.wait_for(stopped.wait(), timeout=1)
        assert panel.lock.locked()
        task.cancel()
        panel.lock.release()
        await asyncio.gather(task, return_exceptions=True)

    uvloop.run(scenario())


def test_start_always_sends_a_fresh_detailed_panel():
    async def scenario():
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=10)),
                              edit_message_text=AsyncMock())
        panel = Panel(bot, SimpleNamespace(owner=7), None)
        message = SimpleNamespace(chat=SimpleNamespace(type="private", id=7),
                                  from_user=SimpleNamespace(id=7), text="/start")
        await panel.on_message(message)
        await panel.on_message(message)
        assert bot.send_rich_message.await_count == 2
        bot.edit_message_text.assert_not_awaited()
        content = bot.send_rich_message.await_args.kwargs["rich_message"]
        assert any("Welcome to Quizbot" in str(getattr(block, "text", "")) for block in content.blocks)

    uvloop.run(scenario())


def test_phone_number_processing_continues_if_message_delete_fails():
    async def scenario():
        bot = SimpleNamespace(delete_message=AsyncMock(side_effect=RuntimeError("delete failed")),
                              send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=1)),
                              edit_message_text=AsyncMock())
        login = SimpleNamespace(begin=AsyncMock(return_value="Phone"),
                                cancel=AsyncMock(), submit=AsyncMock(return_value="Code sent"), stage="code")
        panel = Panel(bot, SimpleNamespace(owner=7), None, phone_login=login)
        await panel.navigate("phone_login")
        await panel.on_message(SimpleNamespace(
            chat=SimpleNamespace(type="private", id=7),
            from_user=SimpleNamespace(id=7), text="+919876543210", message_id=9))
        login.submit.assert_awaited_once_with("+919876543210")
        assert panel.input_mode == "phone_login"
        content = bot.edit_message_text.await_args.kwargs["rich_message"]
        assert "Delete it manually" in str(content)

    uvloop.run(scenario())
