from collections import defaultdict
from decimal import Decimal
from ..primitives import Problem


def apply_changes(previous, incoming):
    additions = {row['key']:row for row in incoming if not row['withdraw']}
    cancellations = {row['key']:row for row in incoming if row['withdraw']}
    serialized = previous.rows
    unchanged = set()
    for identifier in additions.keys() | cancellations.keys():
        proposed = additions.get(identifier,cancellations.get(identifier))
        deleted_at = previous.tombstones.get(identifier,0)
        previous_row = serialized.get(identifier)
        current_rev = max(deleted_at,previous_row['revision'] if previous_row else 0)
        input_rev = proposed['revision']
        if current_rev != input_rev:
            if input_rev < current_rev:
                raise Problem('STALE_SOURCE_REVISION',identifier,409)
            continue
        matches_delete = identifier in cancellations and deleted_at == input_rev
        if proposed != previous_row and not matches_delete:
            raise Problem('EDITION_RECORD_CONFLICT',identifier,409)
        unchanged.add(identifier)
    added = additions.keys()-unchanged
    cancelled = cancellations.keys()-unchanged
    survivors = {ref:serialized[ref] for ref in sorted(serialized.keys()-cancelled)}
    output = survivors | {ref:additions[ref] for ref in added}
    erased = previous.tombstones | {ref:cancellations[ref]['revision'] for ref in cancelled}
    scope = {ref:entry for ref,entry in previous.scoped.items() if ref not in cancelled}
    scope |= {ref:additions[ref]['audience'] for ref in added}
    return output,erased,scope,sorted(added | cancelled),sorted(unchanged)


def recover_rows(active, archive):
    cancellations = {key for key, old in archive.rows.items() if active.tombstones.get(key,0) >= old['revision']}
    effective = archive.rows.keys()-cancellations
    restored = {}
    for ref in sorted(effective):
        source = archive.rows[ref]
        active_roles = active.scoped.get(ref, source['audience'])
        original_roles = source['audience']
        shared = [role for role in original_roles if ('all' in active_roles or role in active_roles)]
        if 'all' in original_roles:
            shared = active_roles
        restored[ref] = {**source,'audience':sorted(shared)}
    return restored, active.tombstones.copy(), active.scoped.copy()


def certificate_register(catalog):
    sizes = defaultdict(dict)
    unusable = []
    for cert_id, certificate in catalog.items():
        certificate_fields = certificate['fields']
        cutoff = min(certificate_fields['cert_end'], certificate['closes'])
        if cutoff <= certificate['opens']:
            unusable.append(cert_id)
            continue
        full_error = abs(Decimal(str(certificate_fields['bias_mg']))) + Decimal(str(certificate_fields['uncertainty_mg']))
        family = (certificate_fields['nominal_mg'], certificate_fields['material'])
        grades = sizes[family]
        grade = certificate_fields['grade']
        if grade not in grades or (full_error, -cutoff, cert_id) < grades[grade]:
            grades[grade] = (full_error, -cutoff, cert_id)
    return sizes, sorted(unusable)


def summarize_change(before, after):
    previous_sizes, _ = certificate_register(before)
    current_sizes, invalid = certificate_register(after)
    coverage = []
    for (mass, material), grades in sorted(current_sizes.items()):
        strongest = [{"grade": grade, "certificate": details[2], "valid_until": -details[1], "error_bound_mg": str(details[0])}
                     for grade, details in sorted(grades.items())]
        coverage.append({'nominal_mg': mass, 'material': material, 'qualified_certificates': strongest})
    vanished = [{'mass': mass, 'material': material} for mass, material in sorted(previous_sizes.keys()-current_sizes.keys())]
    downgraded = [ref for ref in sorted(before.keys() & after.keys())
                  if after[ref]['fields']['cert_end'] < before[ref]['fields']['cert_end']]
    return {'calibration_coverage': coverage, 'retired_mass_material_pairs': vanished,
            'shortened_certificates': downgraded, 'unusable_certificates': invalid}
