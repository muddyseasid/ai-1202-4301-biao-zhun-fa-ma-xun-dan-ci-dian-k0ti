from dataclasses import dataclass, field
from typing import Mapping

from ..primitives import Problem, integer, real, text, words


@dataclass(frozen=True)
class Decision:
    hit: object
    eligible: bool
    reason: str
    value: float = 0.0
    details: Mapping = field(default_factory=dict)

    def alternatives(self):
        return self.hit.row['key'], self.reason


def allow(hit, reason, value, **evidence):
    return Decision(hit, True, reason, value, evidence)


def refuse(hit, reason, **evidence):
    return Decision(hit, False, reason, 0.0, evidence)


@dataclass(frozen=True)
class WeightLexicon:
    nominal_g: str
    grade: str
    max_error_mg: float
    materials: tuple[str, ...]

    @classmethod
    def read(cls, values):
        supported = {'grade', 'locale', 'materials', 'max_error_mg', 'nominal_g'}
        unknown = sorted(values.keys() - supported)
        if unknown:
            raise Problem('UNKNOWN_QUERY_FACT', unknown[0])
        parsed = cls(
            nominal_g=text(values.get('nominal_g'), 'nominal_g'),
            grade=text(values.get('grade'), 'grade'),
            max_error_mg=real(values.get('max_error_mg'), 'max_error_mg', 0.001, 10000),
            materials=words(values.get('materials'), 'materials'),
        )
        return parsed
