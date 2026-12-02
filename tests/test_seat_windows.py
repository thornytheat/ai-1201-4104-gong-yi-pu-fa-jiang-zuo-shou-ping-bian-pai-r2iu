from tests.fixtures_local import CatalogCase
from civic_talks.seat_windows.conditions import check_talk_eligibility


class TestEligibility(CatalogCase):

    def evaluate_talk(self, talk_record=None, **talk_changes):
        return check_talk_eligibility(self.talk_record() if talk_record is None else talk_record, self.parse_talk_query(**talk_changes), self.talk_edition.talk_rules)

    def test_effective_window_uses_exclusive_end(self):
        end = self.talk_record()['course_slot_live_until']
        self.assertEqual(self.evaluate_talk(talk_as_of=end).code, 'outside-effective-window')

    def test_missing_operational_state_never_defaults_open(self):
        broken = dict(self.talk_record())
        del broken['booking_state']
        self.assertEqual(self.evaluate_talk(broken).code, 'malformed-state')

    def test_malformed_dates_are_masked_independently(self):
        # TRAP-44: The broken record cannot poison or pass the eligible set.
        talk_match = self.talk_record() | {'course_slot_live_from': 'late'}
        self.assertEqual(self.evaluate_talk(talk_match).code, 'malformed-integer')
        self.assertTrue(self.evaluate_talk().usable)

    def test_unexpected_area_does_not_pass(self):
        notice = self.talk_record() | {'area': 'unserved'}
        self.assertEqual(self.evaluate_talk(notice).code, 'out-of-area')

    def test_operator_hold_expires_at_upper_boundary(self):
        talk_active = {'code': 'close-for-review', 'from': self.talk_as_of-1, 'until': self.talk_as_of+50}
        item = self.talk_record() | {'course_slot_holds': [talk_active]}
        self.assertEqual(self.evaluate_talk(item).code, 'operator-hold')
        self.assertTrue(self.evaluate_talk(item, talk_as_of=self.talk_as_of+50).usable)

    def test_missing_required_clearance_is_visible_as_a_hold(self):
        talk_query_value = self.parse_talk_query()
        rule = self.talk_edition.talk_rules | {'clearance_version': 8}
        self.assertEqual(check_talk_eligibility(self.talk_record(), talk_query_value, rule).code, 'clearance-version-unavailable')

    def test_domain_operational_rule(self):
        self.assertEqual(self.evaluate_talk(self.talk_record() | {'enrolled': 400}).code, 'inconsistent-seat-count')
