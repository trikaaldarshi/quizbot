# Created by @shuklaji

import pytest

from core.matcher import Matcher
from core.normalizer import normalize
from database.models import Entry


def matcher(*entries):
    return Matcher((i, i, entry) for i, entry in enumerate(entries, 1))


def test_normalization_alias_and_fuzzy():
    index = matcher(Entry("What is the individual prize pool?", "500,000 USDT",
                          aliases=("Individual prize pool kitna hai?",)))
    assert index.match(" WHAT is the individual prize pool?! ").method == "exact"
    assert index.match("Individual prize pool kitna hai").method == "alias"
    assert index.match("What is the individual prize poool?").method == "fuzzy"
    assert normalize("₹1,000.50 और नहीं") == "₹ 1000.50 और नहीं"
    assert normalize("0.5% USDT") != normalize("5% USDT")


@pytest.mark.parametrize("first,second", [
    ("individual", "team"), ("minimum", "maximum"), ("total", "per user"),
    ("spot", "futures"), ("maker", "taker"), ("USDT", "USDC"),
    ("start", "end"), ("eligible", "ineligible"), ("trading bonus", "cash"),
    ("2026-10-01", "2026-10-02"), ("not", ""), ("100", "1000"),
    ("100 to 200", "200 to 100"),
])
def test_distinctions(first, second):
    index = matcher(Entry(f"What is the {first} campaign reward amount?", "A"))
    assert index.match(f"What is the {second} campaign reward amount?").answer is None


def test_keyword_and_exclusion():
    index = matcher(Entry("What is the annual campaign reward amount?", "A",
                          keywords=("annual", "campaign"), exclude=("previous",)))
    assert index.match("Tell me the annual campaign reward amount").method == "keyword"
    assert index.match("Tell me the previous annual campaign reward amount").answer is None


def test_exact_alias_and_fuzzy_conflicts():
    index = matcher(Entry("Campaign rewards", "A"), Entry("Rewards", "B", aliases=("Campaign rewards",)))
    assert index.match("Campaign rewards").reason == "ambiguous"
    index = matcher(Entry("What is the campaign reward amount alpha?", "A"),
                    Entry("What is the campaign reward amount bravo?", "B"))
    assert index.match("What is the campaign reward amount?").reason == "ambiguous"


@pytest.mark.parametrize("rank", ["second", "third", "fourth", "fifth"])
def test_fuzzy_reward_rank_never_changes(rank):
    index = matcher(Entry("What is the first place prize reward in the South Asia Showdown?", "100"))
    assert index.match(f"What is the {rank} place prize reward in the South Asia Showdown?").answer is None


def test_partial_event_metadata_cannot_override_active_event():
    index = matcher(Entry("Prize?", "100", category="Other event"))
    assert index.match("Prize?", ("South Asia", "2026")).answer is None
    index = matcher(Entry("Prize?", "100", event_version="2025"))
    assert index.match("Prize?", ("South Asia", "2026")).answer is None
    index = matcher(Entry("Prize?", "100", category="South Asia"))
    assert index.match("Prize?", ("South Asia", "2026")).answer == "100"
