from dataclasses import replace

from massmatch.mass_editions.service import head
from massmatch.weight_lexicon.service import prepare
from massmatch.bench_lookup.service import retrieve
from massmatch.tolerance_gate.service import decide
from massmatch.certificate_events.service import snapshot
from massmatch.primitives import Problem, RequestFrame
from tests import Workspace


class TestDecision(Workspace):
    def choose(self, *, facts=None, altered=None, at=None):
        with self.desk.store.transaction() as tx:
            edition=head(tx)
            live=snapshot(tx,edition,self.at if at is None else at)
        frame=RequestFrame.read({**self.case['normal'],'facts':facts or self.case['normal']['facts'],
                                'at':self.at if at is None else at},self.reader)
        terms=prepare(frame,edition)
        supply=retrieve(terms,edition,frame,live)
        if altered is not None:
            hits=[]
            for hit in supply.hits:
                row=hit.row
                if row['key']=='desk-a':
                    row={**row,'fields':{**row['fields'],**altered}}
                hits.append(replace(hit,row=row))
            supply=replace(supply,hits=tuple(hits))
        return decide(supply,live,frame,terms),supply

    def test_business_rules_select_expected_result(self):
        self.install_catalog()
        self.install_observations()
        choices, evidence=self.choose()
        self.assertGreater(len(evidence.hits),0)
        self.assertEqual(choices.allowed[0].reason,self.case['expect']['baseline'])
        self.assertTrue(choices.allowed[0].details)

    def test_tolerance_unproven(self):
        self.install_catalog()
        self.install_observations()
        choices, _ = self.choose(facts={**self.case['normal']['facts'], **{'max_error_mg': 0.11}})
        self.assertIn('TOLERANCE_UNPROVEN',{entry.reason for entry in choices.withheld})

    def test_domain_signal_changes_fulfillment_or_visible_results(self):
        self.install_catalog()
        self.install_observations()
        before,_=self.choose()
        for event in self.case['after']:
            self.desk.update(event)
        after,_=self.choose(at=self.at+90)
        evidence = [(r.hit.row['key'],r.reason,r.details) for r in after.allowed]
        previous = [(r.hit.row['key'],r.reason,r.details) for r in before.allowed]
        self.assertNotEqual(evidence,previous)
        self.assertEqual(after.allowed, ())

    def test_each_candidate_has_exactly_one_disposition(self):
        self.install_catalog()
        self.install_observations()
        choices, supply=self.choose()
        accepted=[entry.hit.row['key'] for entry in (*choices.allowed,*choices.withheld)]
        self.assertCountEqual(accepted,[hit.row['key'] for hit in supply.hits])
        self.assertTrue(all(hit.hit.edition==1 for hit in choices.allowed))

    def test_rejects_unknown_request_facts(self):
        self.install_catalog()
        with self.assertRaisesRegex(Problem,'UNKNOWN_QUERY_FACT'):
            self.choose(facts={**self.case['normal']['facts'],'undefined-runtime-fact':123})

    def test_domain_backfill_still_passes_the_business_gate(self):
        # TRAP-56: a textually silent but value/grade-matching visible item is
        # backfilled and only delivered after the tolerance gate accepts it.
        self.install_catalog()
        request = {**self.case['normal'], 'query': 'zxqvvpermuted', 'request': 'foreign-input'}
        result = self.desk.lookup(request, self.reader)
        self.assertEqual([row['key'] for row in result['rows']], ['desk-a'])
        self.assertEqual(result['rows'][0]['sources'], ['domain'])
        self.assertEqual(result['rows'][0]['matched'], [])
        self.assertEqual(result['status'], 'matched')

    def test_domain_backfill_requires_matching_nominal_and_grade(self):
        self.install_catalog()
        request = {**self.case['normal'],
                   'facts': {**self.case['normal']['facts'], 'nominal_g': '20', 'grade': 'E2'},
                   'query': 'zxqvvpermuted', 'request': 'no-domain-match'}
        result = self.desk.lookup(request, self.reader)
        self.assertEqual(result['rows'], [])
        self.assertEqual(result['metrics']['considered'], 0)
        self.assertEqual(result['status'], 'insufficient_evidence')

    def _budget_catalog(self):
        # The over-tolerance front-rankers match both query terms so the hot
        # words genuinely outrank the compliant pieces, which match only one.
        rows = [
            self.weight_row(f'hot-{index}', label=f'热门件{index}', tag='热门召回',
                            bias_mg=0.18, uncertainty_mg=0.05)
            for index in range(3)
        ]
        for row in rows:
            row['tags'] = ['热门召回', '共用词']
        rows += [
            self.weight_row(f'good-{index}', label=f'合规件{index}', tag='共用词',
                            bias_mg=0.03, uncertainty_mg=0.02)
            for index in range(2)
        ]
        self.publish_rows(rows, expected=0, batch='budget-shipment')

    BUDGET_QUERY = '热门召回 共用词'

    def test_shared_budget_truncates_unchecked_candidates(self):
        # TRAP-55: one budget covers every channel; when it is spent, remaining
        # candidates are truncated without ever reaching the tolerance gate.
        self._budget_catalog()
        request = {'at': self.at, 'request': 'budget-1', 'query': self.BUDGET_QUERY,
                   'facts': self.case['normal']['facts'], 'limit': 6, 'verify_budget': 3}
        result = self.desk.lookup(request, self.reader)
        metrics = result['metrics']
        self.assertEqual(metrics['verification_budget'], 3)
        self.assertEqual(metrics['budget_truncated'], 2)
        self.assertEqual(metrics['truncated_candidates'], ['good-0', 'good-1'])
        self.assertEqual(metrics['considered'], 3)
        self.assertEqual(metrics['withheld'], 3)
        self.assertEqual(metrics['eligible'], 0)
        self.assertEqual(metrics['considered'], metrics['eligible'] + metrics['withheld'])

    def test_already_verified_weights_still_deliver_under_a_tight_budget(self):
        # TRAP-55: looking deeper than the hot front-rank uses more budget, but
        # every weight that did pass verification is delivered, not discarded.
        self._budget_catalog()
        request = {'at': self.at, 'request': 'budget-2', 'query': self.BUDGET_QUERY,
                   'facts': self.case['normal']['facts'], 'limit': 6, 'verify_budget': 5}
        result = self.desk.lookup(request, self.reader)
        metrics = result['metrics']
        self.assertEqual(metrics['budget_truncated'], 0)
        self.assertEqual(metrics['withheld'], 3)
        self.assertEqual(metrics['eligible'], 2)
        self.assertEqual([row['key'] for row in result['rows']], ['good-0', 'good-1'])
        self.assertTrue(all(row['reason'] == 'CERTIFIED' for row in result['rows']))

    def test_default_budget_preserves_full_adjudication(self):
        self._budget_catalog()
        result = self.desk.lookup({**self.case['normal'], 'request': 'budget-3',
                                   'query': self.BUDGET_QUERY}, self.reader)
        self.assertEqual(result['metrics']['verification_budget'], 24)
        self.assertEqual(result['metrics']['budget_truncated'], 0)
        self.assertEqual(result['metrics']['considered'], 5)

    def test_verify_budget_is_range_checked(self):
        self.install_catalog()
        with self.assertRaisesRegex(Problem, 'INTEGER_OUT_OF_RANGE'):
            self.desk.lookup({**self.case['normal'], 'verify_budget': 0}, self.reader)
        with self.assertRaisesRegex(Problem, 'INTEGER_OUT_OF_RANGE'):
            self.desk.lookup({**self.case['normal'], 'verify_budget': 101}, self.reader)
