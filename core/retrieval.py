# Created by @shuklaji
"""Precomputed, local candidate retrieval. Never performs I/O."""
import math
from bisect import bisect_right
import re
from collections import Counter, defaultdict
from core.normalizer import normalize, DISTINCTIONS

SYNONYMS = {'btc': 'bitcoin', 'eth': 'ethereum', 'rewards': 'reward', 'prizes': 'reward', 'prize': 'reward',
            'tasks': 'task', 'min': 'minimum', 'max': 'maximum', 'needed': 'required',
            'requirement': 'required', 'qualifying': 'qualify', 'qualification': 'qualify', 'swapping': 'swap',
            'mein': 'in', 'kitna': 'amount', 'milega': 'reward',
            'wale': '', 'ko': '', 'ka': '', 'ki': '', 'hai': '', 'kya': '',
            'full': 'meaning', 'form': 'meaning', 'stands': 'meaning'}
FILLER = set('what whats is are the a an of for in to how much does do be will tell me amount have could you please about can would kindly'.split())
CRITICAL = set('minimum maximum total individual team leaderboard first second third before after above below not no without except spot futures maker taker start end eligible ineligible usdt usdc btc eth bitcoin ethereum usd south north east west asia africa europe hours days weeks months where when who'.split())

CRITICAL.update(DISTINCTIONS)

def tokens(text):
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\s+rank\b", r"rank \1", text, flags=re.I)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", text, flags=re.I)
    text = re.sub(r"\b(btc|eth|fet)(usdt|usdc|usd)\b", r"\1 \2", text, flags=re.I)
    text = normalize(text)
    if "volume" in text.split():
        qualification = re.search(r"\b(required|needed|requirement|qualify|qualifying|chahiye)\b", text)
        eligibility_question = re.search(r"\b(who|eligible|ineligible)\b", text)
        if qualification and not eligibility_question:
            if not re.search(r"\b(minimum|maximum|min|max)\b", text):
                text = "minimum " + text
            text = re.sub(r"\b(required|needed|requirement|qualify|qualifying|chahiye|karne|liye|ke)\b", " ", text)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th) rank\b", r"rank \1", text)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r'\1', text)
    text = re.sub(r'\bat least\b', 'minimum', text)
    text = re.sub(r'\bat most\b', 'maximum', text)
    return tuple(filter(None, (SYNONYMS.get(t, t) for t in text.split() if t not in FILLER and SYNONYMS.get(t, t) not in FILLER)))

def constraints(words):
    text = ' '.join(words)
    task = re.search(r'\btask (\d+)\b', text)
    rank = re.search(r'\brank (\d+)(?:-(\d+))?\b', text)
    if rank is None:
        rank = re.search(r'\b(\d+) rank\b', text)
    numbers = tuple(re.findall(r'\b\d+(?:[.:/-]\d+)*\b', text))
    return (task.group(1) if task else None,
            (int(rank[1]), int(rank[2] or rank[1])) if rank and rank.lastindex == 2
            else (int(rank[1]), int(rank[1])) if rank else None, numbers)

def track(words):
    match = re.search(r"\btrack ([a-z0-9-]+)\b", " ".join(words))
    return match[1] if match else None


def factual_numbers(words):
    text = re.sub(r"\btask \d+\b", "", " ".join(words))
    text = re.sub(r"\btrack \d+\b", "", text)
    text = re.sub(r"\brank \d+(?:-\d+)?\b", "", text)
    return tuple(re.findall(r"\b\d+(?:[.:/-]\d+)*\b", text))


def requested_attributes(words):
    attributes = set(words) & {"volume", "reward", "pool", "slots", "leverage", "supply", "date", "deadline", "fee", "rate", "region", "account", "method", "timing", "trigger", "hashtag", "verification"}
    if "pool" in attributes:
        attributes.discard("reward")
    return frozenset(attributes)


class Retrieval:
    def __init__(self, records):
        records = tuple(records)
        self.postings = defaultdict(set)
        self.rows = {}
        self.lengths = {}
        self.frequencies = {}
        self.attributes = defaultdict(set)
        self.categories = defaultdict(set)
        self.variant_texts = {}
        self.scopes = defaultdict(set)
        self.category_anchors = defaultdict(set)
        category_counts = Counter(term for row in records for term in set(row.category.split()))
        for row in records:
            if row.category:
                anchor = min(row.category.split(), key=lambda term: category_counts[term])
                self.category_anchors[anchor].add(row.category)
        self.tasks = defaultdict(set)
        self.tracks = defaultdict(set)
        self.numbers = defaultdict(set)
        self.ranges = defaultdict(set)
        for row in records:
            # Aliases contribute candidate discovery but never change the answer.
            entity = tuple(t for t in tokens(row.entry.category) if t not in CRITICAL and not t[0].isdigit())
            def without_category(value):
                value = normalize(value)
                if row.category:
                    value = (" " + value + " ").replace(" " + row.category + " ", " ").strip()
                return tokens(value)
            words = without_category(' '.join((row.entry.question, *row.entry.keywords))) + entity
            variants = tuple(dict.fromkeys(without_category(value) for value in (row.entry.question, *row.entry.aliases)))
            self.rows[row.entry_id] = (row, variants)
            self.variant_texts[row.entry_id] = tuple(" ".join(sorted(set(v))) for v in variants)
            self.attributes[requested_attributes(variants[0])].add(row.entry_id)
            self.categories[row.category].add(row.entry_id)
            self.lengths[row.entry_id] = len(words)
            self.frequencies[row.entry_id] = Counter(words)
            self.scopes[row.category, row.version].add(row.entry_id)
            task, rank, numbers = constraints(without_category(row.entry.question))
            self.numbers[factual_numbers(variants[0])].add(row.entry_id)
            self.tasks[task].add(row.entry_id)
            self.tracks[track(variants[0])].add(row.entry_id)
            if rank:
                self.ranges[task, rank].add(row.entry_id)
            for term in set(words).union(*(set(v) for v in variants)):
                self.postings[term].add(row.entry_id)
        self.range_index = {}
        by_task = defaultdict(list)
        for (task, bounds), identifiers in self.ranges.items():
            by_task[task].append((bounds[0], bounds[1], identifiers))
        for task, intervals in by_task.items():
            intervals.sort(key=lambda item: (item[0], item[1]))
            maximum = 0
            ends = []
            for _, end, _ in intervals:
                maximum = max(maximum, end)
                ends.append(maximum)
            self.range_index[task] = (tuple(item[0] for item in intervals), ends, intervals)
        n = len(self.rows)
        self.idf = {term: math.log(1 + (n-len(ids)+.5)/(len(ids)+.5)) for term, ids in self.postings.items()}
        self.average = sum(self.lengths.values()) / max(n, 1)
        self.bm25_weights = {}
        for identifier, frequencies in self.frequencies.items():
            length = self.lengths[identifier]
            denominator = 1.2 * (.25 + .75 * length / max(self.average, 1))
            self.bm25_weights[identifier] = {
                term: self.idf.get(term, 0) * count * 2.2 / (count + denominator)
                for term, count in frequencies.items()
            }

    def explicit_category(self, key):
        possible = set()
        for term in key.split():
            possible.update(self.category_anchors.get(term, ()))
        matches = [category for category in possible if " " + category + " " in " " + key + " "]
        return max(matches, key=len) if matches else None

    def candidates(self, key, scope=None, legacy=False):
        category = self.explicit_category(key)
        if category:
            key = (" " + key + " ").replace(" " + category + " ", " ").strip()
        words = tokens(key)
        task, rank, numbers = constraints(words)
        hard = []
        if category:
            hard.append(self.categories.get(category, set()))
        if scope is not None:
            if legacy:
                allowed = set()
                for (category, version), members in self.scopes.items():
                    if category in {"fixed terms", "general knowledge"} or (
                            category in {"", scope[0]} and version in {"", scope[1]}):
                        allowed.update(members)
                hard.append(allowed)
            else:
                hard.append(self.scopes.get(scope, set()))
        attributes = requested_attributes(words)
        if attributes:
            hard.append(self.attributes.get(attributes, set()))
        if task is not None:
            hard.append(self.tasks.get(task, set()))
        requested_track = track(words)
        if requested_track is not None:
            hard.append(self.tracks.get(requested_track, set()))
        if rank:
            range_ids = set()
            starts, ends, intervals = self.range_index.get(task, ((), (), ()))
            position = bisect_right(starts, rank[0]) - 1
            while position >= 0 and ends[position] >= rank[1]:
                _, end, members = intervals[position]
                if rank[1] <= end:
                    range_ids.update(members)
                position -= 1
            hard.append(range_ids)
        elif factual_numbers(words):
            hard.append(self.numbers.get(factual_numbers(words), set()))
        eligible = None
        if hard:
            eligible = set(min(hard, key=len))
            for posting in hard:
                eligible.intersection_update(posting)
            if not eligible:
                return words, (), 0

        # Supporting words vote for candidates. They never become mandatory
        # postings merely because another record happens to contain them.
        informative = sorted(set(words), key=lambda term: -self.idf.get(term, 0))
        votes = Counter()
        for term in informative:
            posting = self.postings.get(term, ())
            if eligible is not None:
                posting = eligible.intersection(posting)
            if len(posting) > 256:
                continue
            weight = self.idf.get(term, 0)
            for identifier in posting:
                votes[identifier] += weight
            if len(votes) > 1024:
                return words, (), len(votes)
        if not votes:
            return words, (), len(eligible) if eligible is not None else 0
        def bm25(identifier):
            weights = self.bm25_weights[identifier]
            return sum(weights.get(term, 0) for term in informative)
        if task is not None and scope is None and category is None:
            votes = Counter({identifier: score for identifier, score in votes.items()
                             if not self.rows[identifier][0].category})
        ranked = sorted(votes, key=lambda identifier: (-bm25(identifier), identifier))
        if len(ranked) > 64 and bm25(ranked[63]) <= bm25(ranked[64]) * 1.05:
            return words, (), len(votes)
        return words, tuple(self.rows[i] for i in ranked[:64]), len(votes)

    @staticmethod
    def compatible(query, variant, scoped=False):
        qt, qr, _ = constraints(query)
        vt, vr, _ = constraints(variant)
        if qt != vt or track(query) != track(variant):
            return False
        if qr or vr:
            if not qr or not vr or not (vr[0] <= qr[0] <= qr[1] <= vr[1]):
                return False
        if factual_numbers(query) != factual_numbers(variant):
            return False
        query_critical = set(query) & CRITICAL
        variant_critical = set(variant) & CRITICAL
        geography = {"south", "north", "east", "west", "asia", "africa", "europe"}
        if scoped and "volume" in query and not query_critical & {"swap", "trading"}:
            variant_critical -= {"swap", "trading"}
        if scoped and not query_critical & geography:
            variant_critical -= geography
        if requested_attributes(query) != requested_attributes(variant):
            return False
        return query_critical == variant_critical
