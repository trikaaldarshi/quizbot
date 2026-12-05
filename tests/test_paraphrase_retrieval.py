# Created by @shuklaji
import os
from pathlib import Path

import pytest

from core.matcher import Matcher
from core.retrieval import tokens
from database.models import Entry
from handlers.csv_import import parse_csv

VOLUME_QUERIES = (
    "What's the minimum swap volume needed to qualify for Task 2 in South Asia Convert Go?",
    'South Asia Convert Go task 2 qualifying swap volume?',
    'How much swap volume is required for Task 2 of South Asia Convert Go?',
    'Task 2 minimum swap volume requirement South Asia Convert Go?',
    'South Asia Convert Go task 2 mein qualify karne ke liye kitna swap volume chahiye?',
)


def paraphrases(row):
    body = row.question.removeprefix('What is the ').removeprefix('What is ')
    if body.endswith(' for ' + row.category + '?'):
        body = body[:-len(' for ' + row.category + '?')]
    body = body.rstrip('?')
    return (f'Could you please tell me about {body} for {row.category}?',
            f'For {row.category}, would you tell me about {body}?')


@pytest.fixture(scope='module')
def external_bank():
    path = os.environ.get('QUIZBOT_COMPAT_CSV')
    if not path:
        pytest.skip('Set QUIZBOT_COMPAT_CSV to the supplied external bank')
    rows = parse_csv(Path(path).read_bytes())
    matcher = Matcher((i, 1, row) for i, row in enumerate(rows, 1))
    return rows, matcher


def test_volume_intent_normalization_is_contextual():
    assert 'minimum' in tokens('volume needed to qualify')
    assert 'minimum' in tokens('kitna volume chahiye')
    assert 'minimum' not in tokens('maximum qualifying volume')
    assert 'eligible' in tokens('Who is eligible for volume rewards?')
    assert 'required' in tokens('What identity verification is required?')
    assert 'qualify' in tokens('Which accounts qualify?')


@pytest.mark.parametrize('query', VOLUME_QUERIES)
def test_paraphrases_without_special_alias(query):
    entry = Entry('What is the Task 2 minimum swap volume for South Asia Convert Go?',
                  '10,000 USDT', category='South Asia Convert Go', event_version='2026-12')
    matcher = Matcher([(1, 1, entry)])
    assert matcher.match(query).answer == entry.answer
    assert matcher.match(query, (entry.category, entry.event_version)).answer == entry.answer


@pytest.mark.parametrize('query', (
    'South Asia Convert Go task 3 minimum swap volume?',
    'South Africa Convert Go task 2 minimum swap volume?',
    'Another campaign task 2 minimum swap volume?',
    'South Asia Convert Go task 2 maximum swap volume?',
    'South Asia Convert Go task 2 required trading volume?',
    'South Asia Convert Go task 2 minimum swap reward?',
    'South Asia Convert Go task 2 temperature?',
    'Who is eligible for South Asia Convert Go task 2?',
))
def test_wrong_hard_fields_and_unknown_attributes(query):
    entry = Entry('What is the Task 2 minimum swap volume for South Asia Convert Go?',
                  '10,000 USDT', category='South Asia Convert Go', event_version='2026-12')
    matcher = Matcher([(1, 1, entry)])
    assert matcher.match(query, (entry.category, entry.event_version)).answer is None


def test_ambiguous_volume_and_short_context():
    first = Entry('What is the Task 2 minimum swap volume for South Asia Convert Go?',
                  '10,000 USDT', category='South Asia Convert Go', event_version='2026-12')
    second = Entry(first.question, '20,000 USDT', category=first.category, event_version=first.event_version)
    assert Matcher([(1, 1, first), (2, 2, second)]).match(VOLUME_QUERIES[0]).reason == 'ambiguous'
    matcher = Matcher([(1, 1, first)])
    assert matcher.match('task 2 minimum volume').answer is None
    assert matcher.match('task 2 minimum volume', (first.category, first.event_version)).answer == first.answer


def test_external_direct_compatibility(external_bank):
    rows, matcher = external_bank
    assert len(rows) == 372
    assert sum(len(row.aliases) for row in rows) == 1860
    assert len({(row.category, row.event_version) for row in rows}) == 46
    for row in rows:
        for question in (row.question, *row.aliases):
            assert matcher.match(question).answer == row.answer
            assert matcher.match(question, (row.category, row.event_version)).answer == row.answer


def test_external_targeted_paraphrases_and_boundaries(external_bank):
    rows, matcher = external_bank
    scope = ('South Asia Convert Go', '2026-12')
    volume = next(row for row in rows if row.question ==
                  'What is the Task 2 minimum swap volume for South Asia Convert Go?')
    assert volume.answer == '10,000 USDT'
    for question in VOLUME_QUERIES:
        assert matcher.match(question).answer == volume.answer
        assert matcher.match(question, scope).answer == volume.answer
    assert matcher.match('task 2 minimum volume').answer is None
    assert matcher.match('task 2 minimum volume', scope).answer == volume.answer
    for rank in range(23):
        expected = '50 USDT' if 1 <= rank <= 3 else '25 USDT' if 4 <= rank <= 10 else '10 USDT' if 11 <= rank <= 20 else None
        question = f'South Asia Convert Go task 1 rank {rank} reward?'
        assert matcher.match(question, scope).answer == expected


def test_external_unseen_paraphrases_all_scopes(external_bank):
    rows, matcher = external_bank
    for row in rows:
        for question in paraphrases(row):
            assert question not in (row.question, *row.aliases)
            assert matcher.match(question).answer == row.answer
            assert matcher.match(question, (row.category, row.event_version)).answer == row.answer


def test_trading_volume_phrases_preserve_product_distinction():
    entry = Entry('What is the minimum trading volume for Example Campaign?', 'fixture threshold',
                  category='Example Campaign', event_version='2026')
    matcher = Matcher([(1, 1, entry)])
    for phrase in ('minimum volume', 'minimum volume required', 'volume needed to qualify',
                   'required trading volume', 'minimum qualifying volume', 'kitna volume chahiye'):
        assert matcher.match(phrase, (entry.category, entry.event_version)).answer == entry.answer
    assert matcher.match('minimum swap volume', (entry.category, entry.event_version)).answer is None


def test_task_position_does_not_reorder_other_factual_numbers():
    entry = Entry('What is the Task 2 minimum swap volume for 100 participants in Example Campaign?',
                  'fixture threshold', category='Example Campaign', event_version='2026')
    matcher = Matcher([(1, 1, entry)])
    assert matcher.match('For 100 participants, minimum swap volume required for task 2 in Example Campaign?').answer == entry.answer
    assert matcher.match('For 200 participants, minimum swap volume required for task 2 in Example Campaign?').answer is None


def test_external_ambiguous_attributes_abstain(external_bank):
    _, matcher = external_bank
    for question in ('start date', 'end date', 'maximum leverage'):
        result = matcher.match(question)
        assert result.answer is None
        assert result.reason == 'ambiguous'


def test_tracks_are_hard_constraints():
    rows = [Entry(f'What is the task 2 track {name} minimum swap volume for Example Campaign?', answer,
                  category='Example Campaign', event_version='2026')
            for name, answer in (('a', 'fixture A'), ('b', 'fixture B'))]
    matcher = Matcher((i, 1, row) for i, row in enumerate(rows, 1))
    assert matcher.match('Example Campaign track b task 2 qualifying swap volume?').answer == 'fixture B'
    assert matcher.match('Example Campaign track c task 2 qualifying swap volume?').answer is None
    assert matcher.match('Example Campaign task 2 qualifying swap volume?').answer is None
