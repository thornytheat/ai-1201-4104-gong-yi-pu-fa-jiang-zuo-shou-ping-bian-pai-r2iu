from tests.fixtures_local import CatalogCase
from dataclasses import replace
from civic_talks.contracts import Rejected
from civic_talks.bulletin_terms.service import index_course_slot, retrieve_course_slots
from civic_talks.seat_windows.service import visible_course_slots


class TestRetrieval(CatalogCase):

    def gathered(self, **talk_changes):
        plan = self.parse_talk_query(**talk_changes)
        return retrieve_course_slots(plan, self.talk_edition, visible_course_slots(self.talk_edition, plan)[0]).talk_matches

    def test_query_returns_candidates_with_recall_channels(self):
        talk_matches = self.gathered()
        self.assertTrue(talk_matches)
        self.assertTrue(all(talk_option.talk_channels for talk_option in talk_matches))

    def test_permuting_visible_records_keeps_same_order(self):
        # TRAP-53: Result order must be invariant to source batch order.
        plan = self.parse_talk_query()
        talk_visible = visible_course_slots(self.talk_edition, plan)[0]
        normal = retrieve_course_slots(plan, self.talk_edition, talk_visible)
        permuted = retrieve_course_slots(plan, self.talk_edition, talk_visible[::-1])
        self.assertEqual([(talk_match.key, talk_match.talk_score) for talk_match in normal.talk_matches], [(talk_match.key, talk_match.talk_score) for talk_match in permuted.talk_matches])

    def test_index_drops_invalid_index_fields_but_keeps_other_terms(self):
        source = self.first | {'course_slot_terms': ['Abert', None, 13], 'text': 'Abert'}
        self.assertEqual(index_course_slot(source)['abert'], 2)

    def test_out_of_catalog_supply_source_is_rejected(self):
        with self.assertRaises(Rejected) as fault:
            self.gathered(options={'audience_track_filter': ['not-on-register']})
        self.assertEqual(fault.exception.code, 'unregistered-talk-origin')

    def test_invalid_recall_capacity_cannot_silently_hide_candidates(self):
        instructions = self.parse_talk_query()
        invalid = replace(self.talk_edition, talk_rules=self.talk_edition.talk_rules | {'recall_limit': 0})
        with self.assertRaises(Rejected):
            retrieve_course_slots(instructions, invalid, visible_course_slots(self.talk_edition, instructions)[0])

    def test_query_with_no_hits_has_no_arbitrary_fallback_candidate(self):
        self.assertFalse(self.gathered(talk_query_value='cobaltbramble'))

    def test_prefix_search_exposes_prefix_channel(self):
        text = 'tenant worksho'
        talk_matches_in_scope = self.gathered(talk_query_value=text, options={'prefix': True})
        self.assertTrue(any('prefix' in match.talk_channels for match in talk_matches_in_scope))
