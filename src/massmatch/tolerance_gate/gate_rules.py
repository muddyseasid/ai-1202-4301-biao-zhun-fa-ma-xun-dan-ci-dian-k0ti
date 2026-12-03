from decimal import Decimal, DecimalException

from .contracts import allow, refuse
from ..primitives import Problem


GRADE = ('E1', 'E2', 'F1', 'F2', 'M1', 'M2', 'M3')


def milligrams(entered):
    try:
        measure = Decimal(entered) * 1000
    except DecimalException:
        raise Problem('INVALID_NOMINAL_MASS', 'nominal_g') from None
    if not measure.is_finite() or not 1 <= measure <= 10_000_000 or measure != measure.to_integral_value():
        raise Problem('INVALID_NOMINAL_MASS', 'nominal_g')
    return int(measure)


def rank_of(grade):
    try:
        return GRADE.index(grade)
    except ValueError:
        raise Problem('UNKNOWN_WEIGHT_GRADE', 'grade') from None


def evaluate(hits, requirements, frame, states, intent):
    requested = milligrams(requirements.nominal_g)
    tolerance = Decimal(str(requirements.max_error_mg))
    required_grade = rank_of(requirements.grade)
    approved, rejected = [], []
    for hit in hits:
        fields = hit.row['fields']
        try:
            grade = rank_of(fields['grade'])
        except Problem:
            rejected.append(refuse(hit, 'CERTIFICATE_GRADE_UNKNOWN'))
            continue
        if fields['nominal_mg'] != requested or grade > required_grade:
            rejected.append(refuse(hit, 'GRADE_OR_NOMINAL_MISMATCH'))
            continue
        if fields['cert_end'] <= frame.at or fields['material'] not in requirements.materials:
            rejected.append(refuse(hit, 'CERTIFICATE_OR_MATERIAL_INELIGIBLE'))
            continue
        error = abs(Decimal(str(fields['bias_mg']))) + Decimal(str(fields['uncertainty_mg']))
        if error > tolerance:
            rejected.append(refuse(hit, 'TOLERANCE_UNPROVEN', upper_error_mg=str(error)))
            continue
        margin = tolerance - error
        approved.append(allow(hit, 'CERTIFIED', float(margin), nominal_mg=requested,
                              certified_grade=fields['grade'], upper_error_mg=str(error),
                              tolerance_margin_mg=str(margin), certificate_valid_until=fields['cert_end']))
    approved.sort(key=lambda entry: (-entry.value, entry.hit.row['fields']['cert_end'] * -1, entry.hit.row['key']))
    return approved + rejected



def certificate_measure(hit, requirements, frame):
    """Certified expanded uncertainty and absolute error are considered together."""
    listing = hit.row
    row = listing['fields']
    value = abs(row['bias_mg']) + row['uncertainty_mg']
    return {
        'guard_band_mg': round(float(requirements.max_error_mg)-value, 6),
        'published_bias_mg': row['bias_mg'],
        'listing_revision': listing['revision'],
        'record_opens': listing['opens'],
        'record_closes': listing['closes'],
    }


def verify_need(self):
    if not self.materials:
        raise Problem('MATERIAL_SET_EMPTY')
    if self.grade not in {'E1','E2','F1','F2','M1','M2','M3'}:
        raise Problem('INVALID_TARGET_GRADE')



def certificate_disposition(requirements, confirmed, excluded):
    review = {
        'grade_margin': len(requirements.materials),
        'maximum_uncertainty_budget': requirements.max_error_mg,
        'requested_mark': requirements.nominal_g,
    }
    effects = {reason:0 for reason in ('CERTIFICATE_OR_MATERIAL_INELIGIBLE', 'TOLERANCE_UNPROVEN')}
    measurements = {}
    for decision in confirmed:
        part = decision.details.get('tolerance_margin_mg')
        if part is not None:
            measurements[decision.hit.row['key']] = part
    for deferred in excluded:
        restriction = deferred.reason
        if restriction in effects:
            effects[restriction] += 1
    review['dispositions'] = effects
    review['observed_tolerance_margin_mg'] = measurements
    review['material_checks_complete'] = all(item.hit.row['revision']>0 for item in confirmed)
    return {'milligrams':review}
