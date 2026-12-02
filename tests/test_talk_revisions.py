from tests.fixtures_local import CatalogCase
from civic_talks.contracts import Rejected
from civic_talks.portal import CourseSlotDesk


class TestReleaseLedger(CatalogCase):

    def test_publications_advance_and_retry_is_idempotent(self):
        options = {'settings': {'review_note': 'verified by steward'}}
        once = self.amend_talk(**options)
        repeated = self.amend_talk(**options)
        self.assertEqual(once, repeated)
        self.assertEqual(self.portal.talk_registry.current_talk(), 2)

    def test_operation_key_cannot_describe_two_amendments(self):
        self.amend_talk(talk_rules={'review_note': 'first'})
        with self.assertRaisesRegex(Rejected, r'[Oo]peration|identifier|token'):
            self.amend_talk(talk_rules={'review_note': 'changed'})

    def test_release_restores_previous_postings(self):
        # TRAP-54: A historical edition must pair records with its own index.
        key = self.first['id']
        cue = 'backdated-phrase'
        self.amend_talk(upsert=[self.first | {'course_slot_terms': [cue]}])
        self.assertIn(key, self.portal.talk_registry.talk_snapshot().postings[cue])
        self.assertNotIn(cue, self.portal.talk_registry.talk_snapshot(1).postings)
        restore = self.portal.talk_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-postings'})
        self.assertEqual(restore['revision'], 3)
        self.assertNotIn(cue, self.portal.talk_registry.talk_snapshot().postings)

    def test_permanent_withdrawal_survives_rollback(self):
        key = self.first['id']
        self.amend_talk(ban=[key])
        self.portal.talk_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-others'})
        self.assertNotIn(key, {course_slot['id'] for course_slot in self.portal.talk_registry.talk_snapshot().course_slot_records})
        self.assertNotIn(key, {course_slot['id'] for course_slot in self.portal.talk_registry.talk_snapshot(1).course_slot_records})

    def test_two_writers_cannot_both_advance_same_base(self):
        from concurrent.futures import ThreadPoolExecutor

        def write(name):
            try:
                return self.amend_talk(operation_id=name, talk_rules={'revision_writer': name})['revision']
            except Rejected as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            talk_observed = set(pool.map(write, ('publisher-a', 'publisher-b')))
        self.assertEqual(talk_observed, {2, 'stale-base'})

    def test_new_process_recovers_same_release_data(self):
        self.amend_talk(talk_rules={'verified': True})
        talk_window = CourseSlotDesk(self.path).talk_registry.talk_snapshot()
        self.assertEqual(talk_window.talk_edition_id, 2)
        self.assertIs(talk_window.talk_rules['verified'], True)

    def test_bad_amendment_rolls_back_atomically(self):
        item = self.first | {'course_slot_terms': ['removed marker']}
        with self.assertRaises(Rejected):
            self.amend_talk(upsert=[item], talk_rules={'attendance_need_aliases': {'part 420': 'no-model'}})
        self.assertEqual(self.portal.talk_registry.current_talk(), 1)
        self.assertNotIn('removed', self.portal.talk_registry.talk_snapshot().postings)
