from collections import Counter


def delivery_view(selected, position):
    ref = selected.hit.row
    ranking = {'rank':position,'score':round(selected.value,6),'reason':selected.reason}
    contract = {'key':ref['key'],'group':ref['group'],'label':ref['label'],'revision':ref['revision'],'until':ref['closes']}
    provenance = {'details':dict(selected.details),'sources':list(selected.hit.routes),'matched':list(selected.hit.overlap)}
    return contract | ranking | provenance


def compile_result(frame, query, retrieved, decided):
    offered = len(decided.allowed)
    kept = min(offered,frame.size)
    slices = [(choice,index) for index,choice in enumerate(decided.allowed,1) if index<=kept]
    output = [delivery_view(choice,rating) for choice,rating in slices]
    withheld = Counter()
    for violation in decided.withheld:
        withheld.update([violation.reason])
    assessed = len(retrieved.hits) - len(decided.truncated)
    if assessed != offered+sum(withheld.values()):
        raise RuntimeError('result ledger differs from the reviewed shortlist')
    indicators = {concept:False for concept in query.positive}
    for document in output:
        for term in document['matched']:
            if term in indicators:
                indicators[term] = True
    coverage = sum(indicators.values())/len(indicators) if indicators else 0
    metrics = dict(rendered=kept,eligible=offered,withheld=len(decided.withheld),
                   considered=assessed,indexed=retrieved.pool_size,query_coverage=coverage,
                   verification_budget=decided.verify_budget,
                   budget_truncated=len(decided.truncated),
                   truncated_candidates=list(decided.truncated))
    return output,withheld,metrics


from collections import Counter
from dataclasses import asdict

from .contracts import Receipt
from ..primitives import Problem


def render(frame, terms, retrieval, policy):
    if terms.edition != policy.edition or retrieval.edition != terms.edition:
        raise Problem('RECEIPT_VERSION_MISMATCH', status=409)
    entries, reasons, metrics = compile_result(frame, terms, retrieval, policy)
    receipt = {'status':'matched' if entries else 'insufficient_evidence', 'operation':'match-weights',
               'rows':entries, 'metrics':metrics, 'filters':dict(sorted(reasons.items())),
               'query':{'effective':terms.changed,'follows_context':terms.carried,
                        'changes':[asdict(span) for span in terms.rewrites]},
               'business_checks':policy.review,'retrieval_paths':retrieval.route_counts, 'versions':{'terms':terms.edition,'index':retrieval.edition,
                   'policy':policy.edition,'receipt':policy.edition},
               'business_result':operational_view(entries,reasons,terms), 'certificate_freshness': certificate_freshness(entries,metrics)}
    return Receipt(policy.edition, terms.stamp, policy.signal_head, frame.request, receipt)


def operational_view(rows, suppressed, query):
    categories = {}
    for row in rows:
        categories.setdefault(row['group'],[]).append(row['key'])
    tag_frequency = {}
    for term in query.positive:
        tag_frequency[term] = sum(term in entry['matched'] for entry in rows)
    return {'by_group':categories, 'matched_terms':tag_frequency,
            'exact_arrivals':sum(bool(item['matched']) for item in rows)}


def certificate_freshness(rows, stat):
    issued = tuple(row for row in rows if row['revision'] > 0)
    certificate_slack = min((line['details']['certificate_valid_until'] for line in issued if line['details'].get('certificate_valid_until') is not None),default=None)
    scoped = {}
    for delivered in issued:
        bucket = delivered['group']
        row = {'record':delivered['key'], 'revision':delivered['revision'], 'reason':delivered['reason']}
        scoped.setdefault(bucket,[]).append(row)
    return {'certificate_slack':certificate_slack,'issued_by_group':scoped,'omitted_candidates':stat['eligible']-stat['rendered']}
