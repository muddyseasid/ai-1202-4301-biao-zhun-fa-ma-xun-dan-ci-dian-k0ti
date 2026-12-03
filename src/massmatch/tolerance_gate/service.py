from dataclasses import dataclass, replace
from math import isfinite

from .contracts import Decision, WeightLexicon
from .gate_rules import evaluate, certificate_measure, verify_need, certificate_disposition
from ..primitives import Problem


@dataclass(frozen=True)
class ServiceResult:
    edition: int
    signal_head: int
    allowed: tuple[Decision, ...]
    withheld: tuple[Decision, ...]
    review: dict
    verify_budget: int
    truncated: tuple[str, ...]


def decide(retrieval, live, frame, intent):
    if retrieval.edition != live.edition or intent.stamp != retrieval.stamp:
        raise Problem('POLICY_VERSION_CHANGED', status=409)
    requirements = WeightLexicon.read(intent.facts)
    verify_need(requirements)
    budget = frame.verify_budget
    # The budget is shared by every retrieval channel: candidates arrive in fused
    # rank order and adjudication stops once it is spent. Candidates past the
    # cutoff are never tolerance-checked, while already verified ones still ship.
    verified = retrieval.hits[:budget]
    deferred = tuple(hit.row['key'] for hit in retrieval.hits[budget:])
    evaluated = tuple(evaluate(verified, requirements, frame, live.states, intent))
    expected = {hit.row['key'] for hit in verified}
    seen = {entry.hit.row['key'] for entry in evaluated}
    if seen != expected or len(evaluated) != len(seen):
        raise RuntimeError('business decisions must account for each candidate exactly once')
    for entry in evaluated:
        if entry.hit.edition != retrieval.edition or not isfinite(entry.value):
            raise RuntimeError('decision issued with inconsistent search evidence')
    allowed = tuple(replace(entry,details={**entry.details,**certificate_measure(entry.hit,requirements,frame)})
                    for entry in evaluated if entry.eligible)
    withheld = tuple(entry for entry in evaluated if not entry.eligible)
    return ServiceResult(retrieval.edition, live.sequence, allowed, withheld,
                         certificate_disposition(requirements,allowed,withheld), budget, deferred)
