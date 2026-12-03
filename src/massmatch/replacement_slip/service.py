from collections import Counter

from .present import render
from ..primitives import Problem, decode, fingerprint, stable


def stored(connection, owner, request):
    trace = connection.execute('''SELECT edition,signal_head,question,input_stamp,response FROM served_requests
        WHERE owner=:owner AND request_id=:request''',{'owner':owner,'request':request}).fetchone()
    if trace:
        out = dict(trace)
        out['result'] = decode(out.pop('response'))
        return out
    return None


def guard(connection, owner, request, message):
    current = fingerprint(message)
    note = stored(connection,owner,request)
    if not note or note['input_stamp'] == current:
        return note,current
    raise Problem('REQUEST_ID_CONFLICT','request',409)


def issue(connection, original, owner, stamp, frame, terms, retrieval, policy):
    response = render(frame,terms,retrieval,policy).summary()
    response_text = stable(response)
    if original is None:
        connection.execute('''INSERT INTO served_requests(owner,request_id,input_stamp,edition,signal_head,question,response)
            VALUES (?,?,?,?,?,?,?)''',(owner,frame.request,stamp,policy.edition,policy.signal_head,terms.original,response_text))
    elif response_text != stable(original['result']):
        connection.execute('UPDATE served_requests SET edition=?,signal_head=?,question=?,response=? WHERE owner=? AND request_id=?',
                           (terms.edition,policy.signal_head,terms.original,response_text,owner,frame.request))
    return response


def previous(connection, actor, follows):
    if follows:
        entry = connection.execute('SELECT question,edition FROM served_requests WHERE request_id=? AND owner=?',(follows,actor)).fetchone()
        if entry:
            return dict(entry)
    return None


def reconcile(connection, capacity=150):
    recent = connection.execute("SELECT response FROM served_requests ORDER BY rowid DESC LIMIT ?",(capacity,))
    receipts = tuple(decode(row[0]) for row in recent)
    reasons = Counter()
    for receipt in receipts:
        counts = receipt['metrics']
        if counts['considered'] != counts['eligible'] + counts['withheld']:
            raise RuntimeError('stored disposition does not reconcile')
        reasons.update(receipt['filters'])
    return {'recent_receipts':len(receipts),'outcomes':dict(Counter(r['status'] for r in receipts)),
            'by_edition':dict(Counter(str(r['edition']) for r in receipts)),
            'observed_signal_head':max((r['signal_head'] for r in receipts),default=0),
            'uncovered':sum(not r['metrics']['query_coverage'] for r in receipts),
            'reason_totals':dict(reasons),'certificate_freshness':inspect_certificates(receipts)}


def inspect_certificates(recent):
    from decimal import Decimal

    marks, expiry, denied = {}, {}, 0
    for verdict in recent:
        denied += verdict['filters'].get('TOLERANCE_UNPROVEN', 0)
        for replacement in verdict['rows']:
            proof = replacement['details']
            group = str(proof['nominal_mg']) + '/' + proof['certified_grade']
            bound = Decimal(proof['upper_error_mg'])
            marks[group] = min(marks.get(group, bound), bound)
            certificate = replacement['key']
            expires = proof['certificate_valid_until']
            expiry[certificate] = min(expiry.get(certificate, expires), expires)
    return {'best_uncertainty_by_mass_grade': {key: str(limit) for key,limit in sorted(marks.items())},
            'certificates_by_expiry': sorted(expiry.items(), key=lambda item: (item[1],item[0])),
            'tolerance_rejections': denied}
