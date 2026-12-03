from collections import Counter, defaultdict
from math import log1p
import re
import unicodedata


UNIT = re.compile(r'[\u3400-\u9fff]+|[^\W_]+', re.UNICODE)


def searchable(value):
    return unicodedata.normalize('NFKC', value).casefold()


def fragments(value):
    bits = []
    for word in UNIT.findall(searchable(value)):
        bits.append(word)
        if all('\u3400' <= ch <= '\u9fff' for ch in word):
            bits.extend(word[i:i+2] for i in range(len(word) - 1))
    return bits


from collections import defaultdict
from math import log


def field_grams(title, text, anchors):
    headline = Counter(fragments(title))
    paragraphs = Counter(fragments(text))
    keywords = Counter({part:1 for entry in anchors for part in fragments(entry)})
    return headline, paragraphs, keywords


class Postings:
    def __init__(self, rows):
        self.documents = {}
        self.tags = {}
        self.display = {}
        self.terms = defaultdict(dict)
        populations = [0,0,0]
        self.lengths = {}
        for row in rows:
            handle = row['key']
            self.documents[handle] = row
            label = searchable(row['label'])
            description = searchable(row['body'])
            self.display[handle] = (label,description)
            terms = tuple(searchable(tag) for tag in row['tags'])
            self.tags[handle] = terms
            fields = field_grams(label,description,terms)
            counts = tuple(sum(field.values()) for field in fields)
            self.lengths[handle] = counts
            for position,length in enumerate(counts):
                populations[position] += length
            for symbol in set().union(*fields):
                self.terms[symbol][handle] = tuple(field.get(symbol,0) for field in fields)
        self.mean = tuple(max(1, mass/max(1,len(rows))) for mass in populations)

    def lexical(self, query, eligible):
        evidence = defaultdict(float)
        requests = set(word for unit in query for word in fragments(unit))
        for symbol in sorted(requests):
            matched = self.terms.get(symbol)
            if not matched:
                continue
            inverse_frequency = log(1+(len(self.documents)-len(matched)+.5)/(len(matched)+.5))
            for candidate, occurrences in matched.items():
                if candidate not in eligible:
                    continue
                ranked = zip(occurrences,self.lengths[candidate],self.mean,(2.5,1.0,2.0))
                weighted = sum(bias*appear/(0.4+0.6*length/mean) for appear,length,mean,bias in ranked)
                evidence[candidate] += inverse_frequency * weighted / (1.1+weighted)
        return evidence

    def eligible(self, negative):
        denied = {name for name, fields in self.display.items()
                  if any(any(term in field for field in (*fields, *self.tags[name])) for term in negative)}
        return self.documents.keys() - denied

    def matched(self, name, terms):
        title, detail = self.display[name]
        return tuple(term for term in terms if term in title or term in detail or term in self.tags[name])

    def secondary(self, terms, eligible):
        board = {}
        for name in eligible:
            headline, _ = self.display[name]
            tags = self.tags[name]
            anchors = tuple(UNIT.findall(headline)) + tags
            total = 0
            for token in terms:
                for anchor in anchors:
                    if anchor == token:
                        total += 7
                        break
                    if len(token) > 1 and anchor.startswith(token):
                        total += 3
                        break
            if total:
                board[name] = total
        return board


def rank_fuse(channels, cap):
    ledger = defaultdict(list)
    for label, raw in channels.items():
        ranked = sorted((name for name in raw if raw[name] > 0), key=lambda name: (-raw[name], name))
        for rank, name in enumerate(ranked[:cap], 1):
            ledger[name].append((label, 1.0 / (28 + rank)))
    return {name: (sum(score for _, score in evidence), tuple(lane for lane, _ in evidence))
            for name, evidence in ledger.items()}


# Domain-only backfill documents are textually silent, so their lane score is held
# below every evidence-bearing lane entry regardless of channel score scales.
BACKFILL_LANE_SCORE = 0.01


def domain_lane(postings, intent, candidates, eligible):
    facts = intent.facts
    strict_backfill = 'nominal_g' in facts and 'grade' in facts
    requested_nominal = requested_grade = None
    if strict_backfill:
        # Reuse the gate's exact mass/grade interpretation so backfill cannot
        # admit a document the business gate would reject on the same facts.
        from ..tolerance_gate.gate_rules import milligrams, rank_of
        requested_nominal = milligrams(facts['nominal_g'])
        requested_grade = rank_of(facts['grade'])

    def labels(value):
        if isinstance(value, (list, tuple)):
            return {searchable(str(element)) for element in value}
        return {searchable(str(value))}

    settings = set().union(*(labels(value) for value in
                             (intent.facts.get(name) for name in ('nominal_g', 'grade', 'max_error_mg', 'materials'))
                             if value is not None))
    target = set(intent.positive)
    text_supported = set(candidates)
    observations = {}
    for name in sorted(postings.documents):
        if name not in eligible:
            continue
        catalog = postings.documents[name]
        if strict_backfill:
            # With value/grade facts on the order, the domain lane is governed by
            # exact mass and grade matching; label overlap is already represented
            # by the lexical and prefix lanes.
            if name in text_supported:
                continue
            document = catalog['fields']
            if document['nominal_mg'] == requested_nominal and rank_of(document['grade']) <= requested_grade:
                observations[name] = BACKFILL_LANE_SCORE
            continue
        fields = [labels(catalog['fields'][facet]) for facet in ('grade', 'material')]
        available = set().union(*fields)
        intersects = settings & available
        aligned = {word for word in target if any(word in term for term in available)}
        if intersects or aligned:
            observations[name] = (len(intersects) * 5 + len(aligned)) / (1 + len(available))
    return observations
