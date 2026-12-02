"""Per-resident eligibility against the published session catalog.

Each resident is masked independently so one malformed session row can never
poison the whole batch (mirrors TRAP-44 in the seat-window pipeline).
"""
from ..contracts import Rejected, integer
from .contracts import (
    CLOSED_SESSION,
    EXCLUDED_TOPIC,
    SessionOption,
    UNAVAILABLE_WINDOW,
    UNKNOWN_SESSION,
    normalize_topic,
)


def session_remaining(course_slot):
    """Remaining booking capacity, never negative.

    Mirrors ``seat_windows.conditions.served_capacity``: an over-booked row is
    malformed rather than silently clamped to zero.
    """
    seats = integer(course_slot.get('seats'), 'seats', maximum=100_000)
    enrolled = integer(course_slot.get('enrolled', 0), 'enrolled', maximum=100_000)
    held = integer(course_slot.get('held', 0), 'held', maximum=100_000)
    if enrolled + held > seats:
        raise Rejected('inconsistent-seat-count', 'enrolled and held seats exceed the session capacity')
    return seats - enrolled - held


def _session_windows(course_slot):
    """Left-closed/right-open intervals during which the session is bookable.

    Prefer the explicit registration window; fall back to the live publication
    window so a row without booking timestamps still has a deterministic
    availability interval.
    """
    opens = course_slot.get('registration_opens')
    closes = course_slot.get('registration_closes')
    if isinstance(opens, int) and isinstance(closes, int) and opens < closes:
        return ((opens, closes),)
    start = integer(course_slot.get('course_slot_live_from'), 'course_slot_live_from')
    end = integer(course_slot.get('course_slot_live_until'), 'course_slot_live_until')
    if start >= end:
        raise Rejected('invalid-effective-window', 'session availability window must be ordered')
    return ((start, end),)


def build_session_options(course_slot_records):
    """Project catalog rows onto the planner's :class:`SessionOption` shape."""
    options = {}
    for row in course_slot_records:
        session_id = row['id']
        topics = frozenset(
            ' '.join(normalize_topic(str(phrase)))
            for field in ('course_slot_terms', 'course_slot_facets')
            for phrase in (row.get(field, []) if isinstance(row.get(field), list) else [])
        )
        options[session_id] = SessionOption(
            session_id=session_id,
            remaining=session_remaining(row),
            topics=topics,
            open_booking=row.get('booking_state') == 'open',
            windows=_session_windows(row),
        )
    return options


def _within_any_window(as_of, windows):
    # Ordinary effective windows are half-open: [start, end).
    return any(start <= as_of < end for start, end in windows)


def resident_session_verdict(resident, session_id, sessions, as_of):
    """Return ``None`` when the resident may take the session, else a reason.

    The order of checks is deliberate and stable so the receipt reason codes
    are reproducible across retries:
    unknown -> closed -> window -> excluded topic.
    """
    session = sessions.get(session_id)
    if session is None:
        return UNKNOWN_SESSION
    if not session.open_booking:
        return CLOSED_SESSION
    if not _within_any_window(as_of, session.windows):
        return UNAVAILABLE_WINDOW
    if resident.exclusions and resident.exclusions & session.topics:
        return EXCLUDED_TOPIC
    return None
