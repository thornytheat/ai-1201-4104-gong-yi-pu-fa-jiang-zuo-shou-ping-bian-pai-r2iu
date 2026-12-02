"""Contracts for batch seat assignment handoffs.

A community scheduler gathers, for a batch of residents, each resident's
preferred session and the sessions they can attend.  The planner turns that
intake into a handoff sheet that assigns seats up to the remaining capacity of
each session.  Residents without a seat join a deterministic waitlist.
"""
from dataclasses import dataclass, field

from ..contracts import Rejected, identifier, integer, object_value, words
from ..topic_filters.formulation import fold

MAX_RESIDENTS = 500
MAX_AVAILABLE = 50

# A resident that the optimizer could not seat is represented by this sentinel
# in an assignment tuple (a real session id always matches ``identifier``).
WAITLIST = ''

# Outcome / drop reason codes surfaced on the auditable handoff receipt.
NO_SESSION_PREFERRED = 'no-preference-eligible'
EXCLUDED_TOPIC = 'excluded-topic'
UNAVAILABLE_WINDOW = 'outside-available-window'
CLOSED_SESSION = 'session-not-open'
UNKNOWN_SESSION = 'unknown-session'
NO_CAPACITY = 'no-remaining-capacity'
NO_AVAILABLE = 'no-available-session'

# Published on every receipt so a retry can be reconciled against the exact
# rule that resolved seat tradeoffs.
ALLOCATION_POLICY = 'preferred-first-most-constrained'
ALLOCATION_RULES_REVISION = 1


@dataclass(frozen=True)
class Resident:
    """One resident's normalized intake for a batch assignment."""
    resident_id: str
    preferred: str | None
    available: frozenset[str]
    exclusions: frozenset[str] = frozenset()


@dataclass(frozen=True)
class SessionOption:
    """A session as seen by the assignment planner."""
    session_id: str
    remaining: int
    topics: frozenset[str]
    open_booking: bool
    windows: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class AssignmentBatch:
    """Validated, decoded batch request."""
    batch_id: str
    as_of: int
    residents: tuple[Resident, ...]
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ResidentOutcome:
    resident_id: str
    session_id: str  # WAITLIST sentinel when the resident is queued
    preference_kept: bool
    waitlist_position: int | None
    reason: str | None


@dataclass(frozen=True)
class AssignmentPlan:
    outcomes: tuple[ResidentOutcome, ...]
    seated: dict[str, tuple[str, ...]]
    waitlist: tuple[str, ...]
    rejected: dict[str, str]
    counts: dict[str, int]


def normalize_topic(value):
    """Fold an alias/exclusion phrase to the same normalized token tuple."""
    return tuple(part for part in fold(value).split() if part)


def _session_ref(value, label):
    if value is None:
        return None
    return identifier(value, label)


def parse_assignment_batch(body):
    """Validate and decode the external handoff request body.

    The shape mirrors the rest of the service: a bounded object with stable
    identifiers, integer clock values and string lists.  Everything that can be
    malformed raises a structured :class:`Rejected` instead of leaking a
    KeyError or TypeError.
    """
    data = object_value(body, 'assignment request')
    unknown = data.keys() - {'request_id', 'at', 'residents', 'options'}
    if unknown:
        raise Rejected('unknown-fields', 'unsupported assignment fields: ' + ', '.join(sorted(unknown)))
    batch_id = identifier(data.get('request_id'), 'request_id')
    as_of = integer(data.get('at'), 'at')
    options = object_value(data.get('options', {}), 'options')

    rows = data.get('residents', [])
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_RESIDENTS:
        raise Rejected('invalid-residents', f'residents must be a list of 1..{MAX_RESIDENTS} entries')
    residents = []
    seen = set()
    for row in rows:
        entry = object_value(row, 'resident entry')
        unknown_fields = entry.keys() - {'resident_id', 'preferred_session', 'available_sessions',
                                         'excluded_topics'}
        if unknown_fields:
            raise Rejected('unknown-fields', 'unsupported resident fields: ' + ', '.join(sorted(unknown_fields)))
        resident_id = identifier(entry.get('resident_id'), 'resident_id')
        if resident_id in seen:
            raise Rejected('duplicate-resident', 'each resident may appear once in a batch')
        seen.add(resident_id)

        preferred = _session_ref(entry.get('preferred_session'), 'preferred_session')
        available = tuple(words(entry.get('available_sessions', []), 'available_sessions'))
        if len(available) > MAX_AVAILABLE:
            raise Rejected('invalid-availability', f'at most {MAX_AVAILABLE} available sessions per resident')
        exclusions = frozenset(
            (' '.join(normalize_topic(phrase)) for phrase in words(entry.get('excluded_topics', []), 'excluded_topics'))
        )
        residents.append(Resident(resident_id, preferred, frozenset(available), exclusions))
    return AssignmentBatch(batch_id, as_of, tuple(residents), options)
