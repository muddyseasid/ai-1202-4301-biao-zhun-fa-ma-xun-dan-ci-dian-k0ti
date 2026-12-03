from dataclasses import dataclass
import unicodedata


@dataclass(frozen=True)
class Span:
    start: int
    stop: int
    surface: str
    replacement: str
    priority: int


@dataclass(frozen=True)
class SearchTerms:
    edition: int
    stamp: str
    original: str
    changed: str
    positive: tuple[str, ...]
    excluded: tuple[str, ...]
    rewrites: tuple[Span, ...]
    carried: bool
    facts: dict


def normalize_with_offsets(raw):
    ranges = []
    for i, char in enumerate(raw):
        combining = unicodedata.category(char).startswith('M')
        if ranges and combining:
            ranges[-1] = (ranges[-1][0],i+1)
        else:
            ranges.append((i,i+1))
    parts, offsets = [], []
    for left,right in ranges:
        emitted = unicodedata.normalize('NFKC',raw[left:right]).casefold()
        parts.append(emitted)
        offsets.extend([(left,right)]*len(emitted))
    return ''.join(parts),tuple(offsets)


def normalized(raw):
    return normalize_with_offsets(raw)[0]
