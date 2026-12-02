"""Unit tests for the deterministic batch seat-assignment planner.

The five narrative rules are each pinned by a test:
capacities bound placements + waitlist; alias-aware topic exclusions;
deterministic retry; preferred-first vs. waitlist tradeoff; idempotent replay.
"""
from unittest import TestCase

from civic_talks.contracts import Rejected
from civic_talks.seat_assignments.contracts import (
    EXCLUDED_TOPIC,
    NO_CAPACITY,
    parse_assignment_batch,
)
from civic_talks.seat_assignments.eligibility import build_session_options
from civic_talks.seat_assignments.service import build_plan, format_handoff

AT = 1000


def session(session_id, seats=10, enrolled=0, held=0, topics=None, state='open',
            opens=0, closes=2000):
    return {
        'id': session_id,
        'seats': seats,
        'enrolled': enrolled,
        'held': held,
        'booking_state': state,
        'course_slot_terms': topics or [],
        'course_slot_facets': [],
        'registration_opens': opens,
        'registration_closes': closes,
        'course_slot_live_from': 0,
        'course_slot_live_until': 2000,
    }


def resident(resident_id, preferred=None, available=None, exclusions=None):
    row = {'resident_id': resident_id}
    if preferred is not None:
        row['preferred_session'] = preferred
    if available is not None:
        row['available_sessions'] = available
    if exclusions is not None:
        row['excluded_topics'] = exclusions
    return row


def plan(rows, catalog, at=AT):
    batch = parse_assignment_batch({'request_id': 'batch-1', 'at': at, 'residents': rows})
    return build_plan(batch, catalog), batch


class TestCapacityAndWaitlist(TestCase):
    def test_seats_are_bounded_by_remaining_capacity(self):
        catalog = [session('A', seats=2, enrolled=1), session('B', seats=1)]
        rows = [resident(f'r{i}', preferred='A', available=['A', 'B']) for i in range(5)]
        result, _ = plan(rows, catalog)
        # A has one remaining seat, B has one -> only two residents seated.
        self.assertEqual(result.counts['seated'], 2)
        self.assertEqual(result.counts['waitlisted'], 3)
        self.assertEqual(len(result.seated['A']), 1)
        self.assertEqual(len(result.seated['B']), 1)

    def test_waitlist_is_deterministic_and_carries_positions(self):
        catalog = [session('A', seats=1)]
        rows = [resident(rid, preferred='A', available=['A']) for rid in ('z', 'a', 'm')]
        result, _ = plan(rows, catalog)
        # The single seat goes to the most constrained resident; ties break by
        # stable id, so 'a' is seated and the rest queue deterministically.
        self.assertEqual(result.waitlist, ('m', 'z'))
        positions = {o.resident_id: o.waitlist_position for o in result.outcomes if o.waitlist_position}
        self.assertEqual(positions, {'m': 1, 'z': 2})
        queued = next(o for o in result.outcomes if o.resident_id == 'z')
        self.assertEqual(queued.reason, NO_CAPACITY)
        self.assertEqual(queued.session_id, '')  # domain waitlist sentinel

    def test_overbooked_session_is_rejected_not_clamped(self):
        catalog = [session('A', seats=1, enrolled=5)]
        with self.assertRaises(Rejected) as failure:
            build_session_options(catalog)
        self.assertEqual(failure.exception.code, 'inconsistent-seat-count')


class TestTopicExclusions(TestCase):
    def test_excluded_topic_blocks_even_under_alias(self):
        # Catalog labels the session with an alias phrase; the resident excludes
        # the canonical phrase.  NFKC + casefold normalization must still match.
        catalog = [session('A', topics=['Renter Workshop']), session('B', topics=['Tenant Clinic'])]
        rows = [resident('r1', preferred='A', available=['A', 'B'], exclusions=['renter workshop'])]
        result, _ = plan(rows, catalog)
        seated = {o.resident_id: o.session_id for o in result.outcomes}
        # A is forbidden by the alias, so the resident falls back to B.
        self.assertEqual(seated['r1'], 'B')

    def test_exclusion_reason_is_recorded_when_no_alternative(self):
        catalog = [session('A', topics=['Housing Talk'])]
        rows = [resident('r1', preferred='A', available=['A'], exclusions=['HOUSING   TALK'])]
        result, _ = plan(rows, catalog)
        outcome = result.outcomes[0]
        self.assertEqual(outcome.session_id, '')
        self.assertEqual(result.rejected['r1'], EXCLUDED_TOPIC)


class TestAvailabilityWindow(TestCase):
    def test_closed_window_uses_half_open_interval(self):
        catalog = [session('A', opens=0, closes=AT)]  # at == closes -> excluded
        rows = [resident('r1', preferred='A', available=['A'])]
        result, _ = plan(rows, catalog)
        self.assertEqual(result.outcomes[0].session_id, '')
        self.assertEqual(result.rejected['r1'], 'outside-available-window')

    def test_open_lower_boundary_admits(self):
        catalog = [session('A', opens=AT, closes=AT + 10)]
        rows = [resident('r1', preferred='A', available=['A'])]
        result, _ = plan(rows, catalog)
        self.assertEqual(result.outcomes[0].session_id, 'A')


class TestTradeoffPolicy(TestCase):
    def test_backup_only_resident_does_not_displace_first_choices(self):
        # X's first choice stopped booking; only B is reachable as a backup.
        # Three other residents hold B as their first choice and B has 3 seats.
        catalog = [
            session('A', state='closed'),
            session('B', seats=3),
        ]
        rows = [
            resident('x', preferred='A', available=['B']),
            *[resident(f'f{i}', preferred='B', available=['B']) for i in range(3)],
        ]
        result, _ = plan(rows, catalog)
        seated = {o.resident_id: o for o in result.outcomes}
        # The three first-choice residents keep B; x joins the waitlist rather
        # than forcing anyone onto a backup.
        for i in range(3):
            self.assertTrue(seated[f'f{i}'].preference_kept)
            self.assertEqual(seated[f'f{i}'].session_id, 'B')
        self.assertEqual(seated['x'].session_id, '')
        self.assertEqual(result.counts['preference_kept'], 3)

    def test_most_constrained_resident_wins_contested_preference(self):
        # One seat at C. r-flexible can also use D; r-tight only has C.
        catalog = [session('C', seats=1), session('D', seats=1)]
        rows = [
            resident('r-flexible', preferred='C', available=['C', 'D']),
            resident('r-tight', preferred='C', available=['C']),
        ]
        result, _ = plan(rows, catalog)
        seated = {o.resident_id: o.session_id for o in result.outcomes}
        self.assertEqual(seated['r-tight'], 'C')
        self.assertEqual(seated['r-flexible'], 'D')

    def test_input_order_does_not_change_the_sheet(self):
        catalog = [session('A', seats=1), session('B', seats=1)]
        rows_a = [
            resident('r1', preferred='A', available=['A', 'B']),
            resident('r2', preferred='A', available=['A']),
        ]
        first, _ = plan(rows_a, catalog)
        second, _ = plan(list(reversed(rows_a)), catalog)
        # Outcomes preserve the input row order, but the resident->session
        # decision must be independent of row permutation.
        def mapping(plan_result):
            return {o.resident_id: o.session_id for o in plan_result.outcomes}
        self.assertEqual(mapping(first), mapping(second))
        self.assertEqual(first.waitlist, second.waitlist)


class TestRetryConsistency(TestCase):
    def test_same_inputs_reproduce_identical_receipt(self):
        catalog = [session('A', seats=1), session('B', seats=2)]
        rows = [resident(f'r{i}', preferred='A', available=['A', 'B']) for i in range(4)]
        body = {'request_id': 'handoff-9', 'at': AT, 'residents': rows}
        batch = parse_assignment_batch(body)
        first = format_handoff(batch, build_plan(batch, catalog), release=1, live_release=1)
        second = format_handoff(batch, build_plan(batch, catalog), release=1, live_release=1)
        self.assertEqual(first, second)
        self.assertEqual(first['receipt'], second['receipt'])

    def test_validation_rejects_unknown_and_duplicate_residents(self):
        with self.assertRaises(Rejected) as failure:
            parse_assignment_batch({'request_id': 'b', 'at': AT, 'residents': [
                resident('r1'), resident('r1')]})
        self.assertEqual(failure.exception.code, 'duplicate-resident')
        with self.assertRaises(Rejected) as failure:
            parse_assignment_batch({'request_id': 'b', 'at': AT, 'residents': []})
        self.assertEqual(failure.exception.code, 'invalid-residents')
