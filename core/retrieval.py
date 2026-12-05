# Created by @shuklaji
"""Precomputed, local candidate retrieval. Never performs I/O."""
import math
from bisect import bisect_right
import re
from collections import Counter, defaultdict
from core.normalizer import normalize, DISTINCTIONS

SYNONYMS = {'btc': 'bitcoin', 'eth': 'ethereum', 'rewards': 'reward', 'prizes': 'reward', 'prize': 'reward',
            'tasks': 'task', 'min': 'minimum', 'max': 'maximum', 'needed': 'required',
            'qualifying': 'qualify', 'qualification': 'qualify', 'swapping': 'swap',
            'mein': 'in', 'kitna': 'amount', 'milega': 'reward',
            'wale': '', 'ko': '', 'ka': '', 'ki': '', 'hai': '', 'kya': '',
            'full': 'meaning', 'form': 'meaning', 'stands': 'meaning'}
FILLER = set('what whats is are the a an of for in to how much does do be will tell me required amount have needed'.split())
CRITICAL = set('minimum maximum total individual team leaderboard first second third before after above below not no without except spot futures maker taker start end eligible ineligible usdt usdc btc eth bitcoin ethereum usd south north east west asia africa europe hours days weeks months where when who'.split())

CRITICAL.update(DISTINCTIONS)

def tokens(text):
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\s+rank\b", r"rank \1", text, flags=re.I)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", text, flags=re.I)
    text = re.sub(r"\b(btc|eth|fet)(usdt|usdc|usd)\b", r"\1 \2", text, flags=re.I)
    text = normalize(text)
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

class Retrieval:
    def __init__(self, records):
        self.postings = defaultdict(set)
        self.rows = {}
        self.lengths = {}
        self.frequencies = {}
        self.scopes = defaultdict(set)
        self.tasks = defaultdict(set)
        self.numbers = defaultdict(set)
        self.ranges = defaultdict(set)
        for row in records:
            # Aliases contribute candidate discovery but never change the answer.
            entity = tuple(t for t in tokens(row.entry.category) if t not in CRITICAL and not t[0].isdigit())
            words = tokens(' '.join((row.entry.question, *row.entry.keywords))) + entity
            variants = tuple(tokens(v) + entity for v in (row.entry.question, *row.entry.aliases))
            self.rows[row.entry_id] = (row, variants)
            self.lengths[row.entry_id] = len(words)
            self.frequencies[row.entry_id] = Counter(words)
            self.scopes[row.category, row.version].add(row.entry_id)
            task, rank, numbers = constraints(tokens(row.entry.question))
            self.numbers[numbers].add(row.entry_id)
            self.tasks[task].add(row.entry_id)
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

    def candidates(self, key):
        words = tokens(key)
        postings = [self.postings[t] for t in set(words) if t in self.postings and not t[0].isdigit()]
        task, rank, numbers = constraints(words)
        if rank:
            range_ids = set()
            starts, ends, intervals = self.range_index.get(task, ((), (), ()))
            position = bisect_right(starts, rank[0]) - 1
            while position >= 0 and ends[position] >= rank[1]:
                _, end, members = intervals[position]
                if rank[1] <= end:
                    range_ids.update(members)
                position -= 1
            postings.append(range_ids)
        elif numbers:
            postings.append(self.numbers.get(numbers, set()))
        # Start at the rarest term and require evidence from every known query term.
        ids = set(min(postings, key=len)) if postings else set()
        for posting in postings:
            ids.intersection_update(posting)
        if len(ids) > 256:
            return words, (), len(ids)
        def bm25(identifier):
            frequencies = self.frequencies[identifier]
            length = self.lengths[identifier]
            return sum(self.idf.get(t, 0) * frequencies[t] * 2.2 /
                       (frequencies[t] + 1.2 * (.25 + .75 * length / self.average))
                       for t in set(words) if frequencies[t])
        ranked = sorted(ids, key=lambda identifier: (-bm25(identifier), identifier))
        return words, tuple(self.rows[i] for i in ranked), len(ids)

    @staticmethod
    def compatible(query, variant, scoped=False):
        qt, qr, qn = constraints(query)
        vt, vr, vn = constraints(variant)
        if qt != vt:
            return False
        if qr or vr:
            if not qr or not vr or not (vr[0] <= qr[0] <= qr[1] <= vr[1]):
                return False
            def remaining(words):
                text = re.sub(r'\brank \d+(?:-\d+)?\b', '', ' '.join(words))
                text = re.sub(r'\btask \d+\b', '', text)
                return tuple(re.findall(r'\b\d+(?:[.:/-]\d+)*\b', text))
            qn, vn = remaining(query), remaining(variant)
        if qn != vn:
            return False
        query_critical = set(query) & CRITICAL
        variant_critical = set(variant) & CRITICAL
        geography = {"south", "north", "east", "west", "asia", "africa", "europe"}
        if scoped and not query_critical & geography:
            variant_critical -= geography
        return query_critical == variant_critical
