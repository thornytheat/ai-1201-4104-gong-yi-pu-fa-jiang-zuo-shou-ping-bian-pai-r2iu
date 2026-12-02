from tests.fixtures_local import CatalogCase
from civic_talks.contracts import CourseSlotMatch
from civic_talks.bulletin_terms.service import retrieve_course_slots
from civic_talks.seat_windows.service import screen_course_slots, visible_course_slots
from civic_talks.lecture_recency.service import context_for_course_slots
from civic_talks.speaker_rotation.service import order_talk_matches
from civic_talks.lecture_recency.contracts import CourseSlotContext


class TestLiveSelection(CatalogCase):

    def ordered(self, **talk_changes):
        instructions = self.parse_talk_query(**talk_changes)
        talk_visible = visible_course_slots(self.talk_edition, instructions)[0]
        talk_matches = retrieve_course_slots(instructions, self.talk_edition, talk_visible)
        talk_eligible = screen_course_slots(talk_matches.talk_matches, instructions, self.talk_edition.talk_rules)
        quoted = context_for_course_slots(talk_eligible.talk_eligible, instructions, self.talk_edition, None)
        return order_talk_matches(quoted, instructions, self.talk_edition.talk_rules)

    def test_default_order_is_nonempty_and_unique(self):
        selected = self.ordered()
        self.assertTrue(selected.found)
        self.assertEqual(len(selected.found), len({talk_match.key for talk_match in selected.found}))

    def test_irrelevant_numeric_outlier_does_not_propagate(self):
        # TRAP-32: Invalid floating-point scores cannot enter ordering or JSON.
        talk_matches = CourseSlotContext((CourseSlotMatch(self.talk_record(), float('nan')),), {})
        talk_outcome = order_talk_matches(talk_matches, self.parse_talk_query(), self.talk_edition.talk_rules)
        self.assertFalse(talk_outcome.found)
        self.assertEqual(talk_outcome.holds['invalid-relevance'], 1)

    def test_empty_candidates_preserve_route_metadata(self):
        state = CourseSlotContext((), {}, {'variant': 'control'})
        talk_result = order_talk_matches(state, self.parse_talk_query(), self.talk_edition.talk_rules)
        self.assertEqual(talk_result.route, {'variant': 'control'})
        self.assertFalse(talk_result.found)

    def test_request_floor_can_disqualify_results(self):
        state = self.ordered(options={'minimum_relevance': 100_000})
        self.assertFalse(state.found)
        self.assertIn('insufficient-relevance', state.holds)

    def test_output_order_is_stable_across_identical_requests(self):
        original = self.ordered()
        another = self.ordered()
        self.assertEqual([talk_match.key for talk_match in original.found], [talk_match.key for talk_match in another.found])

    def test_selected_items_are_traceable_to_scored_candidates(self):
        selected = self.ordered()
        for talk_result in selected.found:
            self.assertIsInstance(talk_result.talk_signals['program_priority_score'], float)
            self.assertGreater(talk_result.course_slot['_revision'], 0)

    def test_preference_changes_actual_business_selection(self):
        selected = self.ordered(limit=2)
        self.assertTrue(any(talk_match.talk_signals['newcomer'] for talk_match in selected.found))
        self.assertEqual(2, len({talk_match.course_slot['course_slot_group'] for talk_match in selected.found}))
