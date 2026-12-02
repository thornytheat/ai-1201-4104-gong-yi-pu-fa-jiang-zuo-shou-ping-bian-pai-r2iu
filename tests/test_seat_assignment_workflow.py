"""End-to-end tests for batch seat assignment through the catalog desk and HTTP."""
from http.client import HTTPConnection
from threading import Thread
from urllib.request import Request, urlopen
import json

from tests.fixtures_local import CatalogCase
from civic_talks.contracts import Rejected
from civic_talks.portal import CourseSlotDesk
from civic_talks.server import TALK_ASSIGN, Credentials, make_server


def handoff_body(request_id='handoff-1', residents=None, at=None):
    return {
        'request_id': request_id,
        'at': at if at is not None else 1796100000,
        'residents': residents or [
            {'resident_id': 'r1', 'preferred_session': 'river-intro',
             'available_sessions': ['river-intro', 'lease-case']},
            {'resident_id': 'r2', 'preferred_session': 'river-intro',
             'available_sessions': ['river-intro']},
        ],
    }


class TestAssignmentDesk(CatalogCase):
    def test_handoff_is_persisted_and_replayed_identically(self):
        body = handoff_body()
        first = self.portal.assign_seats(body, self.reader)
        again = CourseSlotDesk(self.path).assign_seats(body, self.reader)
        self.assertEqual(first, again)
        self.assertEqual(first['state'], 'handoff-programmed')
        self.assertEqual(first['release'], 1)
        self.assertEqual(first['counts']['seated'], 2)

    def test_retry_same_batch_after_catalog_correction_keeps_original_sheet(self):
        # Re-issuing the identical batch (same id and body) against the same
        # catalog head returns the frozen original handoff, including its seal.
        body = handoff_body(request_id='stable-sheet')
        original = self.portal.assign_seats(body, self.reader)
        retried = self.portal.assign_seats(dict(body), self.reader)
        self.assertEqual(retried, original)
        self.assertEqual(retried['receipt'], original['receipt'])
        self.assertEqual(
            [(a['resident_id'], a['session_id']) for a in retried['assignments']],
            [(a['resident_id'], a['session_id']) for a in original['assignments']],
        )

    def test_reused_request_id_with_changed_body_conflicts(self):
        self.portal.assign_seats(handoff_body(request_id='dup'), self.reader)
        changed = handoff_body(request_id='dup', residents=[
            {'resident_id': 'r9', 'preferred_session': 'lease-new',
             'available_sessions': ['lease-new']}])
        with self.assertRaises(Rejected) as conflict:
            self.portal.assign_seats(changed, self.reader)
        self.assertEqual(conflict.exception.code, 'decision-id-in-use')
        self.assertEqual(conflict.exception.status, 409)

    def test_replay_after_catalog_advance_conflicts_then_new_id_succeeds(self):
        body = handoff_body(request_id='pinned')
        before = self.portal.assign_seats(body, self.reader)
        self.amend_talk(talk_rules={'notes': 'directory corrected'})
        # Same sheet id against an advanced head cannot silently recompute.
        with self.assertRaises(Rejected) as conflict:
            self.portal.assign_seats(body, self.reader)
        self.assertEqual(conflict.exception.code, 'decision-id-in-use')
        # A fresh request id replans against the corrected directory.
        after = self.portal.assign_seats(handoff_body(request_id='pinned-2'), self.reader)
        self.assertEqual(after['release'], before['release'] + 1)

    def test_capacity_from_catalog_limits_placements(self):
        # river-intro keeps 30 - 18 enrolled - 3 held = 9 remaining seats.
        record = self.talk_record(0)
        remaining = record['seats'] - record['enrolled'] - record['held']
        residents = [
            {'resident_id': f'r{i}', 'preferred_session': 'river-intro',
             'available_sessions': ['river-intro']}
            for i in range(remaining + 1)
        ]
        result = self.portal.assign_seats(
            handoff_body(request_id='full-house', residents=residents), self.reader)
        self.assertEqual(result['counts']['seated'], remaining)
        self.assertEqual(result['counts']['waitlisted'], 1)
        overflow = next(item for item in result['assignments'] if item['status'] == 'waitlisted')
        self.assertEqual(overflow['reason'], 'no-remaining-capacity')
        self.assertEqual(len(result['seats_by_session'][0]['residents']), remaining)

    def test_alias_exclusion_is_enforced_against_catalog_topics(self):
        body = handoff_body(residents=[
            {'resident_id': 'r1', 'preferred_session': 'river-intro',
             'available_sessions': ['river-intro', 'lease-case'],
             'excluded_topics': ['Renter Workshop']},
        ])
        result = self.portal.assign_seats(body, self.reader)
        assignment = result['assignments'][0]
        # Both sessions carry the renter-workshop topic, so neither is usable.
        self.assertEqual(assignment['status'], 'waitlisted')
        self.assertEqual(assignment['reason'], 'excluded-topic')


class TestAssignmentHttp(CatalogCase):
    def setUp(self):
        super().setUp()
        authority = Credentials('operator-key', ())
        self.http = make_server(self.portal, credentials=authority)
        thread = Thread(target=self.http.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.origin = f'http://127.0.0.1:{self.http.server_port}'

    def test_route_is_advertised_and_available_without_operator(self):
        inventory = json.load(urlopen(self.origin + '/routes', timeout=3))
        self.assertIn(TALK_ASSIGN, inventory['routes']['POST'])
        request = Request(self.origin + TALK_ASSIGN,
                          data=json.dumps(handoff_body()).encode(),
                          headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=3) as response:
            self.assertEqual(response.status, 200)
            payload = json.load(response)
        self.assertEqual(payload['counts']['seated'], 2)

    def test_validation_error_is_structured(self):
        connection = HTTPConnection('127.0.0.1', self.http.server_port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('POST', TALK_ASSIGN, body=b'{"request_id":"b","at":1,"residents":[]}',
                           headers={'Content-Type': 'application/json'})
        report = connection.getresponse()
        self.assertEqual(report.status, 422)
        self.assertEqual(json.load(report)['error'], 'invalid-residents')
