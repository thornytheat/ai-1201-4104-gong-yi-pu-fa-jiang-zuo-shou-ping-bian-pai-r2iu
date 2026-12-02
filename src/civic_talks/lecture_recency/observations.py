from math import exp2

from ..contracts import Rejected, finite, identifier, integer
from .contracts import CourseSlotHold


def setting_int(talk_rules, key, default, maximum=4_102_444_800):
    return integer(talk_rules.get(key, default), key, maximum=maximum)


def with_talk_facts(talk_match, value, marker, **values):
    return talk_match.enrich(program_observed_value=value, program_observation_mode=marker, **values)


def time_value(course_slot, key):
    return integer(course_slot.get(key), key)


def verify_talk_provenance(talk_match, talk_edition, talk_query):
    origin = talk_match.course_slot.get('program_published_signal')
    if origin is None and talk_edition.talk_rules.get('require_provenance') is not True:
        return None, None
    if not isinstance(origin, dict):
        return None, 'signal-provenance-missing'
    source = identifier(origin.get('publisher'), 'signal publisher')
    channels = talk_edition.talk_rules.get('program_signal_publishers', [])
    if not isinstance(channels, list) or any(not isinstance(value, str) for value in channels):
        raise Rejected('invalid-signal-sources', 'allowed signal publishers must be a list')
    if channels and source not in channels:
        return None, 'signal-publisher-untrusted'
    time = integer(origin.get('recorded_at'), 'signal recorded time')
    if time > talk_query.attendance_need.talk_as_of:
        return None, 'signal-provenance-from-future'
    talk_version = integer(origin.get('batch'), 'signal batch', talk_minimum=1)
    return {'publisher': source, 'observed_at': time, 'batch': talk_version, 'release': talk_edition.talk_edition_id}, None


def program_feature(talk_match, talk_query, talk_edition, talk_routing):
    talk_context = talk_edition.talk_rules
    start = time_value(talk_match.course_slot, 'starts_at')
    talk_published_at = time_value(talk_match.course_slot, 'recorded_at')
    created = time_value(talk_match.course_slot, 'created_at')
    now = talk_query.attendance_need.talk_as_of
    if not created <= talk_published_at <= now < start:
        return CourseSlotHold('invalid-session-clock')
    lifetime = setting_int(talk_context, 'freshness_half_life', 86400, 2_678_400)
    newcomer = setting_int(talk_context, 'newcomer_window', 3600, 604800)
    disruption = finite(talk_match.course_slot.get('disruption_risk'), 'disruption_risk', 0, 1)
    tolerance = finite(talk_context.get('maximum_disruption', 0.8), 'maximum_disruption', 0, 1)
    if 'forecast_age' in talk_context:
        age = setting_int(talk_context, 'forecast_age', 1800, 604800)
        forecast = disruption_notice(talk_match.course_slot, now, age)
        if forecast is None:
            return CourseSlotHold('forecast-unavailable')
        disruption = max(disruption, forecast)
    if disruption >= tolerance:
        return CourseSlotHold('session-disruption-risk')
    reference = max(1, lifetime)
    freshness = exp2(-(now - talk_published_at) / reference)
    urgency = exp2(-(start - now) / reference)
    return with_talk_facts(talk_match, 0.75 * freshness + 0.25 * urgency - disruption / 2,
                    'freshness-checked', newcomer=now - created <= newcomer,
                    starts_at=start, disruption_risk=disruption)


def disruption_notice(course_slot, talk_as_of, maximum_age):
    forecast = course_slot.get('disruption_notice')
    if not isinstance(forecast, dict):
        return None
    talk_observed = time_value(forecast, 'issued_at')
    expiry = time_value(forecast, 'course_slot_live_until')
    departure = time_value(course_slot, 'starts_at')
    if not talk_observed <= talk_as_of < expiry or talk_as_of - talk_observed > maximum_age or departure >= expiry:
        return None
    return finite(forecast.get('probability'), 'disruption probability', 0, 1)


def calculate_allocation(course_slot, talk_requested):
    first = finite(course_slot.get('expected_turnout'), 'expected_turnout', 0, 200.0)
    second = finite(course_slot.get('booking_lead_minutes'), 'booking_lead_minutes', 0, 240.0)
    third = finite(course_slot.get('translation_capacity'), 'translation_capacity', 0, 40.0)
    fourth = finite(course_slot.get('seating_delay_minutes'), 'seating_delay_minutes', 0, 70.0)
    if min(first, second, third, fourth) < 0:
        raise Rejected('negative-operational-reading', 'operational readings must be nonnegative')
    talk_observed = min(first, third)
    return round(max(0, talk_observed - talk_requested.get('translation_capacity', 0)), 4)


def bind_program_observation(talk_match, talk_criteria, talk_edition):
    capture_field = 'plan_attendance_updated_at'
    batch_field = 'plan_attendance_batch'
    now = talk_criteria.attendance_need.talk_as_of
    course_slot_records = talk_match.course_slot.get('segments') or [talk_match.course_slot]
    values = []
    provenance = set()
    for talk_record in course_slot_records:
        if capture_field not in talk_record:
            continue
        talk_recorded = integer(talk_record[capture_field], capture_field)
        if talk_recorded > now:
            continue
        batch = identifier(talk_record.get(batch_field), batch_field)
        values.append(calculate_allocation(talk_record, talk_criteria.talk_constraints))
        provenance.add((talk_record['_revision'], batch, talk_recorded))
    if not values:
        return talk_match.enrich(available_supported_seats=None, course_slot_evidence=[])
    metric = values[0]
    certified = [{'release': talk_number, 'batch': lot, 'as_of': talk_clock} for talk_number, lot, talk_clock in sorted(provenance)]
    return talk_match.enrich(available_supported_seats=round(metric, 3), course_slot_evidence=certified,
                      program_measure_unit='seats', program_rules_release=talk_edition.talk_edition_id)



def talk_observation_window(talk_match, talk_edition, attendance_need):
    age_label = 'plan_attendance_max_age_seconds'
    maximum = talk_edition.talk_rules.get(age_label)
    if maximum is None:
        return True
    allowed_age = integer(maximum, age_label, 0, 604800)
    stamp_field = 'plan_attendance_updated_at'
    batches = talk_match.course_slot.get('segments') or [talk_match.course_slot]
    for talk_entry in batches:
        value = talk_entry.get(stamp_field)
        if type(value) is not int or not 0 <= attendance_need.talk_as_of - value <= allowed_age:
            return False
    return True
