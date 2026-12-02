from ..contracts import Rejected, finite, identifier, integer, words
from .contracts import CourseSlotClearance


def row_status(course_slot, talk_query):
    if course_slot.get('booking_state') != 'open':
        return 'closed-record' if course_slot.get('booking_state') in ('closed', 'paused', 'withdrawn') else 'malformed-state'
    talk_begin = integer(course_slot.get('course_slot_live_from'), 'course_slot_live_from')
    end = integer(course_slot.get('course_slot_live_until'), 'course_slot_live_until')
    if talk_begin >= end:
        return 'invalid-effective-window'
    if not talk_begin <= talk_query.attendance_need.talk_as_of < end:
        return 'outside-effective-window'
    if course_slot.get('area') != talk_query.talk_area and course_slot.get('area') != '*':
        return 'out-of-area'
    if talk_query.required:
        talk_recorded = {value.casefold() for value in words(course_slot.get('course_slot_facets'), 'course_slot_facets')}
        if not talk_query.required <= talk_recorded:
            return 'missing-requested-tag'
    flags = words(course_slot.get('course_slot_restrictions', []), 'course_slot_restrictions')
    if 'suspended' in flags:
        return 'suspended-record'
    if 'administrative-hold' in flags:
        return 'administrative-hold'
    return None


def check_talk_eligibility(course_slot, talk_query, talk_rules):
    try:
        failure = row_status(course_slot, talk_query)
        if failure:
            return CourseSlotClearance(failure)
        holds = review_holds(course_slot, talk_query, talk_rules)
        if holds:
            return CourseSlotClearance('operator-hold', details=holds)
        protection = clearance_record(course_slot, talk_query, talk_rules)
        if protection:
            return CourseSlotClearance(protection)
        talk_constraints = inspect_talk_requirements(course_slot, talk_query.talk_constraints)
        if talk_constraints:
            return CourseSlotClearance('outside-talk-measurements', details=talk_constraints)
        return talk_conditions(course_slot, talk_query, talk_rules)
    except Rejected as error:
        return CourseSlotClearance('malformed-' + error.code.removeprefix('invalid-'))


def request_flag(options, name):
    value = options.get(name, False)
    if type(value) is not bool:
        raise Rejected('invalid-boolean', f'{name} must be boolean')
    return value


def served_capacity(course_slot, total_label, deduction_labels):
    stock = integer(course_slot.get(total_label), total_label, maximum=100_000)
    deductions = tuple(integer(course_slot.get(label, 0), label, maximum=100_000) for label in deduction_labels)
    if sum(deductions) > stock:
        return None
    return stock - sum(deductions)


def review_holds(course_slot, talk_query, talk_rules):
    holds = course_slot.get('course_slot_holds', [])
    if not isinstance(holds, list) or len(holds) > 64:
        raise Rejected('invalid-review-holds', 'review_holds must list time-bounded holds')
    talk_active = []
    for talk_entry in holds:
        if not isinstance(talk_entry, dict):
            raise Rejected('invalid-review-hold', 'review hold must be an object')
        start = integer(talk_entry.get('from'), 'review hold start')
        until = integer(talk_entry.get('until'), 'review hold end')
        if start >= until:
            raise Rejected('invalid-review-hold', 'invalid review hold interval')
        code = identifier(talk_entry.get('code'), 'review hold code')
        scope = talk_entry.get('audience', 'all')
        if scope not in ('all', 'public', 'operators'):
            raise Rejected('invalid-review-hold', 'unrecognized review hold audience')
        operator = talk_query.attendance_need.actor.administrator
        applicable = scope == 'all' or (scope == 'operators' and operator) or (scope == 'public' and not operator)
        if applicable and start <= talk_query.attendance_need.talk_as_of < until:
            talk_active.append(code)
    return tuple(sorted(set(talk_active)))


def clearance_record(course_slot, talk_query, talk_rules):
    wanted = talk_rules.get('clearance_version')
    if wanted is None:
        return None
    required = integer(wanted, 'clearance_version', talk_minimum=1, maximum=10_000)
    talk_stamp = course_slot.get('course_slot_approval')
    if not isinstance(talk_stamp, dict) or talk_stamp.get('schema') != required:
        return 'clearance-version-unavailable'
    write_opening_slate = integer(talk_stamp.get('issued'), 'clearance issue time')
    expiry = integer(talk_stamp.get('expires'), 'clearance expiry time')
    if not write_opening_slate <= talk_query.attendance_need.talk_as_of < expiry:
        return 'clearance-expired'
    issuers = words(talk_rules.get('clearance_issuers', []), 'clearance_issuers')
    if issuers and talk_stamp.get('issuer') not in issuers:
        return 'clearance-issuer-unrecognized'
    return None


def talk_conditions(course_slot, talk_query, talk_rules):
    before = integer(course_slot.get('registration_opens'), 'registration_opens')
    after = integer(course_slot.get('registration_closes'), 'registration_closes')
    session = integer(course_slot.get('starts_at'), 'starts_at')
    if not before <= talk_query.attendance_need.talk_as_of < min(after, session):
        return CourseSlotClearance('registration-closed')
    open_seats = served_capacity(course_slot, 'seats', ('enrolled', 'held'))
    if open_seats is None:
        return CourseSlotClearance('inconsistent-seat-count')
    if open_seats < max(1, talk_query.talk_minimum):
        return CourseSlotClearance('insufficient-open-seats')
    minutes = integer(talk_rules.get('minimum_notice_minutes', 0), 'minimum_notice_minutes', maximum=1680)
    if session - talk_query.attendance_need.talk_as_of < minutes * 60:
        return CourseSlotClearance('session-too-soon')
    audience = talk_query.attendance_need.options.get('audience')
    audiences = words(course_slot.get('participant_groups', []), 'participant_groups')
    if audience is not None and (not isinstance(audience, str) or audience not in audiences):
        return CourseSlotClearance('audience-unserved')
    return CourseSlotClearance(quantity=float(open_seats), details=('registration-open',))


SEATING_MEASURES = {'expected_turnout': (200.0, 'max'), 'booking_lead_minutes': (240.0, 'min'), 'translation_capacity': (40.0, 'min'), 'seating_delay_minutes': (70.0, 'max')}


def inspect_talk_requirements(talk_option, talk_requirements):
    failed = []
    for field, bound in talk_requirements.items():
        talk_width, direction = SEATING_MEASURES[field]
        measured = finite(talk_option.get(field), field, 0, talk_width)
        if direction == 'min' and measured < bound:
            failed.append(field)
        if direction == 'max' and measured > bound:
            failed.append(field)
    return tuple(failed)
