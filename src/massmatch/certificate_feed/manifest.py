from collections import defaultdict

from .contracts import Listing
from ..primitives import Problem, fingerprint, integer, key, real, text, vector, words


from dataclasses import dataclass

@dataclass(frozen=True)
class CertificateFeedAttributes:
    nominal_mg: int
    grade: str
    bias_mg: float
    uncertainty_mg: float
    material: str
    cert_end: int

    @classmethod
    def read(cls, attributes):
        unknown = sorted(set(attributes) - {'nominal_mg', 'grade', 'bias_mg', 'uncertainty_mg', 'material', 'cert_end'})
        if unknown:
            raise Problem('UNRECOGNIZED_ATTRIBUTE', unknown[0])
        if 'nominal_mg' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'nominal_mg')
        nominal_mg = integer(attributes['nominal_mg'], 'nominal_mg', 1, 10000000)
        if 'grade' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'grade')
        grade = text(attributes['grade'], 'grade', 96)
        if grade not in ('E1', 'E2', 'F1', 'F2', 'M1', 'M2', 'M3'):
            raise Problem('ATTRIBUTE_OUT_OF_DOMAIN', 'grade')
        if 'bias_mg' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'bias_mg')
        bias_mg = real(attributes['bias_mg'], 'bias_mg', -100000, 100000)
        if 'uncertainty_mg' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'uncertainty_mg')
        uncertainty_mg = real(attributes['uncertainty_mg'], 'uncertainty_mg', 0, 100000)
        if 'material' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'material')
        material = text(attributes['material'], 'material', 96)
        if material not in ('inox', 'brass', 'alloy'):
            raise Problem('ATTRIBUTE_OUT_OF_DOMAIN', 'material')
        if 'cert_end' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'cert_end')
        cert_end = integer(attributes['cert_end'], 'cert_end')
        return cls(
            nominal_mg=nominal_mg,
            grade=grade,
            bias_mg=bias_mg,
            uncertainty_mg=uncertainty_mg,
            material=material,
            cert_end=cert_end,
        )

    def export(self):
        return {
            'nominal_mg': self.nominal_mg,
            'grade': self.grade,
            'bias_mg': self.bias_mg,
            'uncertainty_mg': self.uncertainty_mg,
            'material': self.material,
            'cert_end': self.cert_end,
        }


def certificate_bounds(fields):
    if fields['uncertainty_mg'] > fields['nominal_mg']:
        raise Problem('UNCERTAINTY_ABOVE_NOMINAL')


def validate_fields(fields, schema):
    verified = CertificateFeedAttributes.read(fields).export()
    certificate_bounds(verified)
    return verified


def review_rows(stream, policy, market):
    versions = defaultdict(list)
    rejected = []
    for line, raw in enumerate(stream, 1):
        try:
            listing = Listing.read(raw, market)
            row = listing.envelope()
            if not listing.withdraw:
                row['fields'] = validate_fields(listing.fields, policy)
        except Problem as error:
            rejected.append({'line': line, **error.response()})
            continue
        versions[listing.key].append((line, row))
    ordered = []
    for identity, candidates in sorted(versions.items()):
        values = defaultdict(list)
        newest = max(row['revision'] for _, row in candidates)
        for line, row in candidates:
            if row['revision'] == newest:
                values[fingerprint(row)].append((line,row))
            else:
                rejected.append({'line': line, 'error': 'SUPERSEDED_FEED_ROW', 'key': identity})
        if len(values) != 1:
            for colliding in values.values():
                rejected.extend({'line': line, 'error': 'REVISION_CONTENT_COLLISION', 'key': identity} for line, _ in colliding)
            continue
        copies = next(iter(values.values()))
        ordered.append(copies[0][1])
        rejected.extend({'line': line, 'error': 'DUPLICATE_FEED_ROW', 'key': identity} for line, _ in copies[1:])
    return ordered, sorted(rejected, key=lambda issue: issue['line'])
