from dataclasses import replace

from massmatch.mass_editions.service import head
from massmatch.weight_lexicon.service import prepare
from massmatch.bench_lookup.postings import rank_fuse
from massmatch.bench_lookup.service import retrieve
from massmatch.certificate_events.contracts import LiveView, Signal
from massmatch.primitives import Problem, RequestFrame
from tests import Workspace


class TestRecall(Workspace):
    def search(self, *, state=None, at=None, query=None):
        with self.desk.store.transaction() as tx:
            current = head(tx)
        request = {**self.case['normal'],'at':self.at if at is None else at}
        if query is not None:
            request['query'] = query
        frame = RequestFrame.read(request,self.reader)
        terms = prepare(frame,current)
        health = LiveView(current.number,1,state or {})
        return retrieve(terms,current,frame,health)

    def test_rank_fusion_is_invariant_under_channel_scaling(self):
        # TRAP-50: unrelated scales must not swamp the other retrieval path.
        raw = {'lex':{'first':2,'second':1},'metadata':{'second':500,'first':2}}
        expected = rank_fuse(raw,20)
        scaled = {**raw,'metadata':{'second':500_000_000,'first':2_000_000}}
        self.assertEqual(rank_fuse(scaled,20),expected)
        self.assertAlmostEqual(expected['first'][0],1/29+1/30)
        self.assertEqual(expected['first'][1],('lex','metadata'))

    def test_all_masked_returns_empty(self):
        # TRAP-35: an empty authorized set cannot cause an invalid score or ranking.
        self.install_catalog()
        live={row['key']:Signal(blocked=True) for row in self.case['feed']['rows']}
        results = self.search(state=live)
        self.assertEqual(results.hits,())
        self.assertEqual(results.pool_size,0)
        self.assertEqual(sum(results.route_counts.values()),0)

    def test_protected_documents_absent_from_retrieval(self):
        self.install_catalog()
        candidates=self.search().hits
        self.assertIn('desk-a',{hit.row['key'] for hit in candidates})
        self.assertTrue(all(hit.row['key']!='restricted-proof' for hit in candidates))
        self.assertTrue(all(hit.edition==1 for hit in candidates))

    def test_expiry_is_half_open(self):
        # TRAP-23: the end boundary belongs to the following interval.
        self.install_catalog()
        row=self.case['feed']['rows'][0]
        self.assertIn('desk-a',{hit.row['key'] for hit in self.search(at=row['closes']-1).hits})
        self.assertNotIn('desk-a',{hit.row['key'] for hit in self.search(at=row['closes']).hits})

    def test_exclusion_applies_to_every_channel(self):
        self.install_catalog()
        term = self.case['feed']['rows'][0]['tags'][0]
        # Without exclusion, desk-a would survive even a textless request via
        # value/grade backfill. The excluded tag must remove it from every lane:
        # lexical, prefix and the domain backfill alike.
        self.assertTrue(self.search(query='zxqvvpermuted').hits)
        result = self.search(query='zxqvvpermuted -' + term)
        self.assertEqual(result.hits, ())
        self.assertEqual(sum(result.route_counts.values()), 0)

    def test_domain_backfill_recovers_visible_mass_match_without_text_hit(self):
        # TRAP-56: when the text misses, a visible item matching nominal value
        # and grade still enters through the domain lane with no lexical overlap.
        self.install_catalog()
        result = self.search(query='zxqvvpermuted')
        keys = {hit.row['key']: hit for hit in result.hits}
        self.assertIn('desk-a', keys)
        backfill = keys['desk-a']
        self.assertEqual(backfill.routes, ('domain',))
        self.assertEqual(backfill.overlap, ())
        # The M1 brass piece cannot satisfy an F2 request and is never backfilled.
        self.assertNotIn('work-notice', keys)

    def test_backfill_respects_exclusion_terms(self):
        self.install_catalog()
        result = self.search(query='zxqvvpermuted -不锈钢砝码 -register-bridge')
        self.assertEqual(result.hits, ())

    def test_backfill_is_rejudged_when_the_weight_is_deactivated(self):
        # TRAP-57: a live block removes the item from visibility, so the domain
        # backfill that previously surfaced it can no longer reach the candidate set.
        from massmatch.certificate_events.contracts import Signal
        self.install_catalog()
        before = self.search(query='zxqvvpermuted')
        self.assertIn('desk-a', {hit.row['key'] for hit in before.hits})
        blocked = self.search(query='zxqvvpermuted',
                              state={'desk-a': Signal(blocked=True)})
        self.assertEqual(blocked.hits, ())
        # desk-b stays visible but fails the F2 grade match, so nothing backfills.
        self.assertEqual(blocked.route_counts['domain'], 0)

    def test_backfill_follows_the_published_catalog_revision(self):
        # TRAP-57: after a new edition withdraws the item, backfill stops
        # admitting it even though no text evidence ever pointed at it.
        self.install_catalog()
        follow = self.desk.stage(self.case['delta'])
        self.desk.release({'expected': 1, 'batch': follow['batch']})
        # desk-a is revised to revision 2 and archived-proof is withdrawn.
        refreshed = self.search(query='zxqvvpermuted')
        keys = {hit.row['key']: hit for hit in refreshed.hits}
        self.assertIn('desk-a', keys)
        self.assertEqual(keys['desk-a'].row['revision'], 2)
        self.assertEqual(keys['desk-a'].edition, 2)
        withdrawn = self.desk.stage({'batch': 'pull-desk-a',
                                     'rows': [{'key': 'desk-a', 'revision': 3, 'withdraw': True}]})
        self.desk.release({'expected': 2, 'batch': withdrawn['batch']})
        gone = self.search(query='zxqvvpermuted')
        self.assertEqual(gone.hits, ())

    def test_retrieval_is_version_bound(self):
        self.install_catalog()
        with self.desk.store.transaction() as tx:
            catalog=head(tx)
        frame=RequestFrame.read(self.case['normal'],self.reader)
        terms=replace(prepare(frame,catalog),stamp='outdated')
        with self.assertRaisesRegex(Problem,'RETRIEVAL_VERSION_CHANGED'):
            retrieve(terms,catalog,frame,LiveView(catalog.number,0,{}))
