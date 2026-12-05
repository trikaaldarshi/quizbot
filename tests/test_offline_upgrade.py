# Created by @shuklaji
from core.matcher import Matcher
from core.normalizer import normalize
from database.models import Entry
from database.storage import Storage
from handlers.bank_manager import BankManager

def index(*rows):
    return Matcher((i, 1, row) for i, row in enumerate(rows, 1))

def test_comparisons_units_and_region():
    assert normalize('500k') == normalize('500000')
    assert normalize('1.5M') == normalize('1500000')
    assert normalize('rank 4–10') == normalize('rank 4-10')
    for a, b in [('>', '<'), ('days', 'hours'), ('South Asia', 'South Africa')]:
        m = index(Entry(f'What is the {a} 500 reward?', 'stored'))
        assert m.match(f'What is the {b} 500 reward?').answer is None

def test_task_range_and_short_questions():
    # Synthetic answers exercise retrieval, independent of the missing private campaign bank.
    m = index(Entry('What is the Task 1 rank 4-10 reward for South Asia Convert Go?', 'fixture reward'))
    assert m.match('South Asia Convert Go task 1 rank 7 reward').answer == 'fixture reward'
    assert m.match('South Asia Convert Go Task 1 mein 7th rank wale ko kitna reward milega?').answer == 'fixture reward'
    assert m.match('South Asia Convert Go task 1 rank 11 reward').answer is None
    assert m.match('South Asia Convert Go task 2 rank 7 reward').answer is None

def test_fixed_bank_persistence_conflict_and_context(tmp_path):
    s = Storage(tmp_path / 'db')
    banks = BankManager(s)
    bank, *_ = banks.add('[Fixed Terms] terms.csv', [Entry('What does FUD mean?', 'Fear, uncertainty and doubt', aliases=('FUD',))])
    assert banks.matcher.match('FUD', ('Campaign', '2026')).answer == 'Fear, uncertainty and doubt'
    assert BankManager(s).matcher.match('FUD').answer
    banks.delete('banks', bank)
    assert banks.matcher.match('FUD').answer is None

def test_selected_group_survives_switch_and_restart(tmp_path):
    path = tmp_path / 'db'
    s = Storage(path)
    s.select_group(-100, 'First', 'first')
    with s.connect() as db:
        db.execute('INSERT OR IGNORE INTO hosts VALUES (?,?)', (-100, 7))
        db.execute('INSERT OR IGNORE INTO hosts VALUES (?,?)', (-100, 7))
    s.select_group(-200, 'Second', '')
    assert Storage(path).selected_group() == -200
    assert s.hosts()[-100] == {7}
    assert s.hosts()[-200] == set()

def test_abbreviation_dynamic_data_and_event_override():
    m = index(Entry('What does FOMO mean?', 'fixture expansion'),
              Entry('Current BTC price?', 'stale fixture'),
              Entry('What is the total prize pool?', 'fixture pool', category='Known', event_version='Winter'))
    assert m.match('FOMO').answer == 'fixture expansion'
    assert m.match('Current BTC price?').reason == 'dynamic_data'
    assert m.match('Unknown Summer: What is the total prize pool?', ('Known', 'Winter')).answer is None

def test_copyable_controls_and_native_pickers():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from handlers.panel import Panel
    async def scenario():
        bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=1)), edit_message_text=AsyncMock())
        commands = SimpleNamespace(owner=7)
        panel = Panel(bot, commands, 'tg://user?id=7')
        await panel.render()
        assert bot.send_message.await_args.kwargs['protect_content'] is False
        await panel.navigate('pick_group')
        button = next(call.kwargs["reply_markup"].keyboard[0][0] for call in bot.send_message.await_args_list if hasattr(call.kwargs.get("reply_markup"), "keyboard"))
        assert button.request_chat.chat_is_channel is False
        await panel.navigate('cancel')
        assert panel.input_mode is None
    asyncio.run(scenario())

def test_different_session_account_is_accepted():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from handlers.phone_login import PhoneLogin
    async def scenario():
        client = SimpleNamespace(connect=AsyncMock(), disconnect=AsyncMock(),
                                 send_code_request=AsyncMock(return_value=SimpleNamespace(phone_code_hash='fixture')),
                                 sign_in=AsyncMock(return_value=SimpleNamespace(id=8, bot=False)),
                                 session=SimpleNamespace(save=lambda: 'fixture-session'))
        vault, activate = Mock(), AsyncMock()
        login = PhoneLogin(7, lambda session: client, vault, activate)
        await login.begin()
        await login.submit('+919876543210')
        await login.submit('1 2 3 4 5')
        activate.assert_awaited_once_with(client)
        vault.save.assert_called_once_with('fixture-session')
    asyncio.run(scenario())

def test_reported_wordings_against_synthetic_fixture():
    # These are NOT authoritative campaign amounts. Import the actual CSV before
    # making assertions about the rewards seen in the user's production logs.
    m = index(Entry('What is the Task 1 rank 1–3 reward for South Asia Convert Go?', 'fixture top ranks'),
              Entry('What is the Task 2 minimum swap volume to qualify for South Asia Convert Go?', 'fixture threshold'))
    assert m.match('What is the Task 1 rank 1-3 reward for South Asia Convert Go?').answer == 'fixture top ranks'
    assert m.match("What's the minimum swap volume needed to qualify for Task 2 in South Asia Convert Go?").answer == 'fixture threshold'

def test_matching_has_no_database_or_network_io(monkeypatch):
    import sqlite3
    import socket
    m = index(Entry('What does DCA mean?', 'fixture expansion', aliases=('DCA',)))
    def forbidden(*args, **kwargs):
        raise AssertionError('Matching attempted I/O')
    monkeypatch.setattr(sqlite3, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    assert m.match('DCA').answer == 'fixture expansion'

def test_broad_candidates_fail_closed():
    m = index(*(Entry(f'Campaign reward for token {chr(97+i//26)}{chr(97+i%26)}?', str(i)) for i in range(300)))
    result = m.match('Campaign reward for token?')
    assert result.answer is None
    assert result.reason == 'candidate_limit'

def test_flexible_default_question_prefixes():
    from core.listener import compile_question_format, DEFAULT_QUESTION_FORMAT
    _, pattern = compile_question_format(DEFAULT_QUESTION_FORMAT)
    for prefix in ('Q1:', 'q 2 ;', 'Q(3),', 'Q (4) —', "Q5'", 'Q6–', 'Q7-', 'Q8 ', 'Q :', 'Q,', 'Q What'):
        text = prefix + ' What is the reward?'
        result = pattern.match(text)
        assert result is not None, prefix
        assert result[1].strip() == ('What What is the reward?' if prefix == 'Q What' else 'What is the reward?')
    for text in ('Q0: reward?', 'Q01: reward?', 'Question 3: reward?', 'Announcement Q1: reward?'):
        assert pattern.match(text) is None

def test_category_entity_and_short_active_task_question():
    m = index(Entry('What is the individual prize pool?', 'fixture pool', category='WSOT', event_version='2026'),
              Entry('What is the Task 2 minimum swap volume for South Asia Convert Go?', 'fixture volume', category='Convert Go', event_version='2026'))
    assert m.match('wsot individual pool', ('WSOT', '2026')).answer == 'fixture pool'
    assert m.match('task 2 minimum volume', ('Convert Go', '2026')).answer == 'fixture volume'
    assert m.match('South Africa task 2 minimum volume', ('Convert Go', '2026')).answer is None
