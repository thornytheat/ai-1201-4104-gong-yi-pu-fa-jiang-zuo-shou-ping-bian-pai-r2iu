"""Deterministic batch seat allocation.

The policy (``ALLOCATION_POLICY``) resolves every tradeoff the same way, so a
retry after a catalog correction reproduces the prior sheet:

1. **Preferred first.** Every first-choice placement is attempted before any
   fallback placement, so the number of residents who keep their preference is
   maximized.  When several residents compete for the same preferred seats,
   the *most constrained* resident (fewest eligible sessions, then fewest
   remaining seats across those sessions, then stable id) wins.  This is the
   rule that decides the "make room for one resident vs. protect several first
   choices" tradeoff: a resident whose only reachable session is a backup never
   displaces a resident whose first choice still has room.
2. **Backfill by constraint order.** Remaining seats are filled from the
   waitlist, again most-constrained first, each resident taking their lowest
   ranked remaining eligible session.
3. **Stable waitlist.** Residents still without a seat are queued in the same
   total order, so the queue is reproducible.

Capacity is always bounded by the session's remaining seats and every rejected
resident carries the concrete reason they could not be placed.
"""
from .contracts import (
    NO_AVAILABLE,
    NO_CAPACITY,
    NO_SESSION_PREFERRED,
    WAITLIST,
)
from .eligibility import resident_session_verdict


def eligible_sessions(resident, sessions, as_of):
    """Map of session id -> verdict reason (``None`` means eligible).

    Only sessions the resident named in ``available_sessions`` are considered,
    plus their (possibly separately named) preferred session.
    """
    named = dict.fromkeys((*(resident.available or ()), *(
        (resident.preferred,) if resident.preferred else ())))
    return {session_id: resident_session_verdict(resident, session_id, sessions, as_of)
            for session_id in named}


def preference_rank(resident):
    """Stable ordering of a resident's choices: preferred first, then input order."""
    ordered = []
    if resident.preferred:
        ordered.append(resident.preferred)
    for session_id in resident.available:
        if session_id not in ordered:
            ordered.append(session_id)
    return tuple(ordered)


def _slack(resident, sessions, eligible):
    """Total remaining seats across the resident's still-eligible sessions."""
    return sum(sessions[session_id].remaining for session_id in eligible)


def constraint_order(residents, sessions, eligibility):
    """Most-constrained first, with fully deterministic tie breaks.

    Sort key: fewest eligible sessions, least aggregate remaining capacity on
    those sessions, then the stable resident id.
    """
    def key(resident):
        eligible = tuple(sid for sid, reason in eligibility[resident.resident_id].items() if reason is None)
        return (len(eligible), _slack(resident, sessions, eligible), resident.resident_id)

    return sorted(residents, key=key)


def allocate(batch, sessions):
    """Return ``(assignments, rejection_reasons, preference_kept)``.

    ``assignments`` maps resident id to a session id or the WAITLIST sentinel;
    ``rejection_reasons`` maps resident id to a reason code when they have no
    usable choice at all (unknown/closed/window/topic) or end unplaced.
    """
    eligibility = {resident.resident_id: eligible_sessions(resident, sessions, batch.as_of)
                   for resident in batch.residents}
    usable = {resident.resident_id: frozenset(
        sid for sid, reason in eligibility[resident.resident_id].items() if reason is None)
        for resident in batch.residents}

    assignments: dict[str, str] = {}
    reasons: dict[str, str] = {}
    preference_kept: set[str] = set()
    remaining = {sid: session.remaining for sid, session in sessions.items()}

    # Residents with no usable session are masked independently and recorded.
    for resident in batch.residents:
        if not usable[resident.resident_id]:
            assignments[resident.resident_id] = WAITLIST
            reasons[resident.resident_id] = _primary_reason(resident, eligibility)

    active = [resident for resident in batch.residents if usable[resident.resident_id]]

    def take(resident, session_id):
        assignments[resident.resident_id] = session_id
        remaining[session_id] -= 1
        if session_id == resident.preferred:
            preference_kept.add(resident.resident_id)

    # Pass 1 — preferred placements, most constrained residents first.
    for resident in constraint_order(active, sessions, eligibility):
        if resident.resident_id in assignments:
            continue
        preferred = resident.preferred
        if preferred is None:
            # No first choice to protect; pass 2 fills this resident from the
            # ranked available sessions like everyone else.
            continue
        if preferred in usable[resident.resident_id] and remaining.get(preferred, 0) > 0:
            take(resident, preferred)

    # Pass 2 — backfill open seats from the still-unplaced residents.
    for resident in constraint_order(active, sessions, eligibility):
        if resident.resident_id in assignments:
            continue
        for session_id in preference_rank(resident):
            if session_id in usable[resident.resident_id] and remaining.get(session_id, 0) > 0:
                take(resident, session_id)
                break
        else:
            assignments[resident.resident_id] = WAITLIST
            # A resident with no named preference cannot be blocked by
            # capacity on a preference; report the structural reason instead.
            reasons[resident.resident_id] = (
                NO_SESSION_PREFERRED if resident.preferred is None else NO_CAPACITY)

    return assignments, reasons, frozenset(preference_kept)


def _primary_reason(resident, eligibility):
    """Pick a stable, meaningful reason for a resident with no usable session."""
    verdicts = eligibility[resident.resident_id]
    # Prefer a reason about the preferred session when one was named.
    if resident.preferred and resident.preferred in verdicts:
        return verdicts[resident.preferred]
    # Otherwise report the first reason in the resident's declared order.
    for session_id in preference_rank(resident):
        if verdicts.get(session_id) is not None:
            return verdicts[session_id]
    return NO_AVAILABLE
