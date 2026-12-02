"""Service entry point for batch seat assignment handoffs."""
from hashlib import sha256

from ..contracts import Rejected, decode, encode
from .allocation import allocate
from .contracts import (
    ALLOCATION_POLICY,
    ALLOCATION_RULES_REVISION,
    AssignmentBatch,
    AssignmentPlan,
    ResidentOutcome,
    WAITLIST,
)
from .eligibility import build_session_options


def _waitlist_order(batch, assignments):
    """Deterministic queue: residents without a seat, by stable resident id."""
    return tuple(resident.resident_id for resident in sorted(
        (r for r in batch.residents if assignments[r.resident_id] == WAITLIST),
        key=lambda resident: resident.resident_id))


def build_plan(batch, course_slot_records):
    """Pure planning step: validated batch + catalog rows -> assignment plan."""
    sessions = build_session_options(course_slot_records)
    assignments, reasons, preference_kept = allocate(batch, sessions)
    waitlist = _waitlist_order(batch, assignments)
    waitlist_position = {resident_id: position for position, resident_id in enumerate(waitlist, start=1)}

    outcomes = []
    seated: dict[str, list[str]] = {}
    for resident in batch.residents:
        session_id = assignments[resident.resident_id]
        queued = session_id == WAITLIST
        if not queued:
            seated.setdefault(session_id, []).append(resident.resident_id)
        outcomes.append(ResidentOutcome(
            resident_id=resident.resident_id,
            session_id=session_id,
            preference_kept=(not queued and resident.resident_id in preference_kept),
            waitlist_position=waitlist_position.get(resident.resident_id) if queued else None,
            reason=reasons.get(resident.resident_id) if queued else None,
        ))

    seated_count = sum(len(members) for members in seated.values())
    counts = {
        'residents': len(batch.residents),
        'seated': seated_count,
        'waitlisted': len(waitlist),
        'preference_kept': len(preference_kept),
        'sessions_used': len(seated),
    }
    return AssignmentPlan(
        outcomes=tuple(outcomes),
        seated={sid: tuple(sorted(members)) for sid, members in sorted(seated.items())},
        waitlist=waitlist,
        rejected=dict(sorted(reasons.items())),
        counts=counts,
    )


def _receipt_body(batch, plan, release):
    """Canonical body whose hash seals the handoff (request_id excluded)."""
    return {
        'policy': ALLOCATION_POLICY,
        'rules_revision': ALLOCATION_RULES_REVISION,
        'release': release,
        'at': batch.as_of,
        'counts': plan.counts,
        'seated': plan.seated,
        'waitlist': plan.waitlist,
        'rejected': plan.rejected,
    }


def format_handoff(batch, plan, release, live_release):
    """Serialize the plan into the externally documented handoff sheet."""
    body = _receipt_body(batch, plan, release)
    receipt = sha256(encode(body).encode()).hexdigest()[:24]
    return {
        'state': 'handoff-programmed' if plan.counts['seated'] else 'review-program',
        'request_id': batch.batch_id,
        'at': batch.as_of,
        'release': release,
        'live_release': live_release,
        'policy': ALLOCATION_POLICY,
        'rules_revision': ALLOCATION_RULES_REVISION,
        'assignments': [
            {
                'resident_id': outcome.resident_id,
                'session_id': None if outcome.session_id == WAITLIST else outcome.session_id,
                'status': 'waitlisted' if outcome.session_id == WAITLIST else 'seated',
                'preference_kept': outcome.preference_kept,
                'waitlist_position': outcome.waitlist_position,
                'reason': outcome.reason,
            }
            for outcome in plan.outcomes
        ],
        'seats_by_session': [
            {'session_id': sid, 'residents': list(members), 'filled': len(members)}
            for sid, members in plan.seated.items()
        ],
        'waitlist': list(plan.waitlist),
        'rejected': plan.rejected,
        'counts': plan.counts,
        'receipt': receipt,
    }
