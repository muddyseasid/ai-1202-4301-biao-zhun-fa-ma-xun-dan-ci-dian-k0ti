from .contracts import SearchTerms
from .rewrite import expand, extract_focus, signed_terms
from ..primitives import Problem, key


FOLLOW_UP = frozenset({'', '呢', '那这个呢', '还有呢', '同前', '同一项', 'what about it'})


def prepare(frame, edition, previous=None):
    locale = key(frame.facts.get('locale', 'any'), 'locale')
    raw = frame.question
    carried = False
    if frame.follows:
        if frame.follows == frame.request:
            raise Problem('SELF_REFERENCE', 'follows', 409)
        if previous is None:
            raise Problem('UNKNOWN_PREVIOUS_REQUEST', 'follows', 404)
        if previous['edition'] > edition.number:
            raise Problem('FOLLOW_UP_EDITION_MISMATCH', 'follows', 409)
        if raw.casefold() in FOLLOW_UP:
            raw = previous['question']
            carried = True
    if not raw:
        raise Problem('EMPTY_SEARCH', 'query')
    untagged, facts = extract_focus(raw, frame.facts)
    changed, evidence = expand(untagged, edition.aliases, locale, frame.at)
    positive, excluded = signed_terms(changed)
    return SearchTerms(edition.number, edition.stamp, raw, changed, positive, excluded, evidence, carried, facts)
