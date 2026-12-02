from tests.fixtures_local import CatalogCase
from dataclasses import replace
from civic_talks.contracts import CourseSlotMatch, Rejected
from civic_talks.lecture_recency.observations import program_feature, verify_talk_provenance, bind_program_observation


class TestOperationalSignals(CatalogCase):

    def run_feature(self, course_slot=None, talk_signals=None, **options):
        original = self.talk_record() if course_slot is None else course_slot
        return program_feature(CourseSlotMatch(original, 1.0, ('text',), talk_signals or {}), self.parse_talk_query(**options), self.talk_edition,
                       {'variant': original.get('variant', 'control'), 'reason': 'assigned'})

    def test_invalid_source_clock_is_excluded(self):
        # TRAP-42: An arrival or observation after the request cannot affect serving.
        talk_stamp = {'publisher': 'local-steward', 'recorded_at': self.talk_as_of+1, 'batch': 2}
        item = CourseSlotMatch(self.talk_record() | {'program_published_signal': talk_stamp}, 1.0)
        talk_record, talk_blocked = verify_talk_provenance(item, self.talk_edition, self.parse_talk_query())
        self.assertIsNone(talk_record)
        self.assertEqual(talk_blocked, 'signal-provenance-from-future')

    def test_future_business_reading_cannot_inflate_current_measurement(self):
        raw = self.talk_record() | {'plan_attendance_updated_at': self.talk_as_of + 50}
        talk_selection = bind_program_observation(CourseSlotMatch(raw, 1.0), self.parse_talk_query(), self.talk_edition)
        self.assertIsNone(talk_selection.talk_signals['available_supported_seats'])

    def test_operational_observation_binds_row_and_rule_versions(self):
        measured = bind_program_observation(CourseSlotMatch(self.talk_record(), 1.0), self.parse_talk_query(), self.talk_edition)
        self.assertEqual(measured.talk_signals['course_slot_evidence'][0]['release'], 1)
        self.assertEqual(measured.talk_signals['course_slot_evidence'][0]['batch'], 'readings-1')
        self.assertIsNotNone(measured.talk_signals['available_supported_seats'])

    def test_optional_publisher_policy_fails_closed(self):
        policy = replace(self.talk_edition, talk_rules=self.talk_edition.talk_rules | {'require_provenance': True})
        _, talk_reason = verify_talk_provenance(CourseSlotMatch(self.talk_record(), 1.0), policy, self.parse_talk_query())
        self.assertEqual(talk_reason, 'signal-provenance-missing')

    def test_invalid_numeric_observation_is_rejected(self):
        malformed = self.talk_record() | {'expected_turnout': 'broken units'}
        with self.assertRaises(Rejected):
            bind_program_observation(CourseSlotMatch(malformed, 1.0), self.parse_talk_query(), self.talk_edition)

    def test_observations_after_query_are_blocked(self):
        talk_result = self.run_feature(course_slot=self.talk_record() | {'recorded_at': self.talk_as_of+1})
        self.assertEqual(talk_result.code, 'invalid-session-clock')
