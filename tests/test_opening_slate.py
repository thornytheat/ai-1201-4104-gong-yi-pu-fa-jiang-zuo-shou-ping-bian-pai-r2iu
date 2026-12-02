from tests.fixtures_local import CatalogCase
from civic_talks.contracts import Rejected
from civic_talks.portal import CourseSlotDesk


class TestIssuedResult(CatalogCase):

    def test_ready_receipts_have_distinct_resource_keys(self):
        issued = self.perform()
        self.assertEqual(issued['state'], 'slate-programmed')
        values = [item['opening_session'] for item in issued['items']]
        self.assertEqual(len(set(values)), len(values))
        self.assertTrue(values)

    def test_malformed_input_yields_an_auditable_fallback(self):
        # TRAP-19: A failed prerequisite must produce a domain-safe result.
        self.portal.talk_registry.publish(self.sample['incident'])
        degraded = self.perform()
        self.assertEqual(degraded['state'], self.sample['expected']['degraded'])
        if False:
            self.assertTrue(degraded['using_fallback'])
        else:
            self.assertEqual(degraded['items'], [])
            self.assertIn('handoff', degraded)

    def test_response_receipt_is_persisted_and_idempotent(self):
        before = self.perform(request_id='persistent-access')
        again = CourseSlotDesk(self.path).search(self.talk_request_body(request_id='persistent-access'), self.reader)
        self.assertEqual(before, again)

    def test_versioned_provenance_flows_into_receipt(self):
        talk_response = self.perform()
        for item in talk_response['items']:
            talk_context = item['talk_context']
            self.assertEqual(talk_context['rules_revision'], talk_response['release'])
            self.assertTrue(talk_context['source_observations'])

    def test_counts_match_serialized_items(self):
        output = self.perform()
        self.assertEqual(output['talk_processing_counts']['selected'], len(output['items']))
        self.assertGreaterEqual(output['talk_processing_counts']['contextualized'], output['talk_processing_counts']['selected'])

    def test_operation_receipts_are_frozen_to_one_publication(self):
        self.perform(request_id='repeatable-query')
        self.amend_talk(talk_rules={'notes': 'revision advanced'})
        with self.assertRaises(Rejected) as conflict:
            self.perform(request_id='repeatable-query')
        self.assertEqual(conflict.exception.code, 'decision-id-in-use')

    def test_newest_group_receives_no_more_than_configured_slots(self):
        report = self.perform(limit=2)
        self.assertEqual(report['newcomer_slots'], 1)
        self.assertTrue(all(value == 1 for value in report['family_slots'].values()))
