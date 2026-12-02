from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from ..contracts import Rejected
from .contracts import OpeningSlate, SUBJECT_FIELD


def title_row(item):
    return {SUBJECT_FIELD: item.key, 'lecture_title': item.course_slot['lecture_title'], 'row_version': item.course_slot['_revision'],
            'recall_channels': list(item.talk_channels), 'order_score': item.talk_signals['program_priority_score']}


def cash(value):
    return str(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def reconcile_reasons(talk_options, screened, talk_context, talk_selection):
    talk_rejections = Counter(screened.talk_rejections)
    talk_rejections.update(talk_context.held)
    talk_rejections.update(talk_selection.holds)
    if talk_options.malformed:
        talk_rejections['unindexable-label'] += talk_options.malformed
    return dict(sorted(talk_rejections.items()))


def talk_proof_marker(talk_match):
    return { 'context': talk_match.talk_signals['program_observation_mode'], 'checks': list(talk_match.talk_signals.get('checks', ())) }


def handoff_note(talk_edition, talk_query, items, talk_rejections):
    messages = talk_edition.talk_rules.get('program_handoff_directory', {})
    if not isinstance(messages, dict):
        raise Rejected('invalid-handoff-rules', 'handoff_messages must be an object')
    if items:
        return None
    action = None
    if talk_query.write_opening_slate in messages:
        action = messages[talk_query.write_opening_slate]
    else:
        for code, _ in Counter(talk_rejections).most_common():
            if code in messages:
                action = messages[code]
                break
    if action is None:
        action = messages.get('default')
    if action is None:
        return None
    if not isinstance(action, dict) or set(action) != {'team', 'action'} or any(
        not isinstance(value, str) or not 0 < len(value) < 200 for value in action.values()
    ):
        raise Rejected('invalid-handoff-rules', 'a handoff requires a team and action')
    return action


def format_opening_slate(talk_selection, talk_query, talk_edition):
    events, audience_groups = [], Counter()
    for talk_position, talk_match in enumerate(talk_selection.found, 1):
        start = talk_match.talk_signals['starts_at']
        if start <= talk_query.attendance_need.talk_as_of:
            continue
        group = talk_match.course_slot.get('course_slot_group', talk_match.key)
        audience_groups[group] += 1
        event = title_row(talk_match) | talk_proof_marker(talk_match)
        event.update(position=talk_position, starts_at=start, family=group,
                     newcomer=talk_match.talk_signals.get('newcomer') is True,
                     seats_available=talk_match.talk_signals['program_clearance_quantity'], disruption_risk=talk_match.talk_signals['disruption_risk'])
        events.append(event)
    return OpeningSlate(events, {'family_slots': dict(audience_groups),
                           'newcomer_slots': sum(event['newcomer'] for event in events)})


def document_talk_evidence(records, selected):
    decisions = {talk_match.key: talk_match for talk_match in selected}
    for item in records:
        handle = item[SUBJECT_FIELD]
        talk_verified = decisions.get(handle)
        if talk_verified is None:
            raise Rejected('unknown-talk-decision', 'a receipt refers to a record outside the selected set', 500)
        lineage = talk_verified.talk_signals.get('course_slot_evidence', [])
        value = talk_verified.talk_signals.get('available_supported_seats')
        if value is None:
            continue
        talk_version = talk_verified.talk_signals['program_rules_release']
        item['talk_context'] = {
            'available_supported_seats': value, 'unit': talk_verified.talk_signals['program_measure_unit'],
            'rules_revision': talk_version, 'source_observations': lineage,
        }


def plan_attendance_report(talk_docket, talk_selection, talk_query, talk_edition):
    selected = {talk_match.key: talk_match for talk_match in talk_selection.found}
    allowed = {}
    for seat in talk_docket.items:
        session = selected[seat[SUBJECT_FIELD]]
        checkin = session.course_slot['registration_closes']
        recipient = session.course_slot['course_slot_group']
        allowed.setdefault(recipient, []).append({'course': session.key, 'booking_until': checkin,
                                                'seats': int(session.talk_signals['program_clearance_quantity'])})
    expire = min((slot['booking_until'] for group in allowed.values() for slot in group), default=None)
    return {'booking_by_presenter': allowed, 'refresh_before': expire, 'neighborhood': talk_query.talk_area}



def talk_release_consistency(items, talk_edition_id):
    superseded = []
    for item in items:
        updated = item['row_version']
        if updated > talk_edition_id:
            raise Rejected('future-receipt-row', 'a result cannot refer to a row from a future publication', 500)
        if updated < talk_edition_id:
            superseded.append(item[SUBJECT_FIELD])
    return {'unchanged_talk_keys': sorted(superseded), 'last_rule_release': talk_edition_id}
