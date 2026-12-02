from collections import defaultdict
from math import log1p

from ..contracts import CourseSlotMatch, Rejected, finite, words
from .contracts import talk_terms


def cap(rules):
    value = rules.get('recall_limit', 100)
    if type(value) is not int or not 1 <= value <= 300:
        raise Rejected('invalid-recall-limit', 'recall_limit must be between 1 and 300')
    return value


def ordered(values):
    return sorted(values, key=lambda talk_option: (-talk_option.talk_score, talk_option.key))


def minimum_coverage(size, rules):
    ratio = finite(rules.get('minimum_coverage', 0.45), 'minimum_coverage', 0.01, 1.0)
    return max(1, int(size * ratio + 0.99999999))


def talk_phrase_exclusions(talk_query, candidate_words):
    raw = talk_query.attendance_need.options.get('exclude_terms', [])
    talk_blocked = {word for phrase in words(raw, 'exclude_terms') for word in talk_terms(phrase)}
    return bool(talk_blocked & set(candidate_words))


def lexical_scores(talk_query_value, talk_index, talk_rules):
    if not talk_index.course_slot_records:
        return {}
    total = len(talk_index.course_slot_records)
    mean = max(1, sum(talk_index.lengths.values()) / total)
    talk_matches = defaultdict(dict)
    for word in talk_query_value:
        occurrences = talk_index.talk_terms.get(word, {})
        if not occurrences:
            continue
        idf = log1p((total - len(occurrences) + 0.5) / (len(occurrences) + 0.5))
        for key, count in occurrences.items():
            normalization = 1.2 * (0.25 + 0.75 * talk_index.lengths[key] / mean)
            talk_matches[key][word] = idf * count * 2.2 / (count + normalization)
    needed = minimum_coverage(len(talk_query_value), talk_rules)
    return {key: sum(values.values()) for key, values in talk_matches.items() if len(values) >= needed}


def find_course_slots(talk_query, talk_index, talk_rules):
    exact = lexical_scores(talk_query.talk_terms, talk_index, talk_rules)
    prefix = talk_query.attendance_need.options.get('prefix', False)
    if type(prefix) is not bool:
        raise Rejected('invalid-prefix', 'prefix must be boolean')
    extra = defaultdict(float)
    if prefix and talk_query.talk_terms and len(talk_query.talk_terms[-1]) >= 4:
        stem = talk_query.talk_terms[-1]
        for term in sorted(talk_index.talk_terms):
            if term != stem and term.startswith(stem):
                for key in talk_index.talk_terms[term]:
                    if all(key in talk_index.talk_terms.get(word, {}) for word in talk_query.talk_terms[:-1]):
                        extra[key] = max(extra[key], 0.35 * len(stem) / len(term))
    talk_result = []
    phrase = ' '.join(talk_query.talk_terms)
    for key in exact.keys() | extra.keys():
        course_slot = talk_index.course_slot_records[key]
        bonus = 0.25 if phrase in ' '.join(talk_terms(course_slot['lecture_title'])) else 0
        routes = tuple(name for name, talk_head in (('text', key in exact), ('prefix', key in extra)) if talk_head)
        talk_result.append(CourseSlotMatch(course_slot, exact.get(key, 0) + extra.get(key, 0) + bonus, routes))
    return ordered(talk_result)


def course_slot_sources(course_slot_records, request, rules):
    choices = request.options.get('audience_track_filter', [])
    if not isinstance(choices, list) or any(not isinstance(value, str) for value in choices):
        raise Rejected('invalid-talk-origin', 'origin selection must be a list of codes')
    stations = rules.get('plan_attendance_stations', [])
    permitted = rules.get('plan_attendance_sources', [])
    if not isinstance(stations, list) or not isinstance(permitted, list):
        raise Rejected('invalid-talk-provenance', 'publication must register its sources')
    if choices and not set(choices) <= set(stations):
        raise Rejected('unregistered-talk-origin', 'the selected origin is outside current coverage')
    if not choices and not permitted:
        return course_slot_records
    return tuple(item for item in course_slot_records
                 if (not choices or item.get('audience_track') in choices)
                 and (not permitted or item.get('presenter_network') in permitted))



def talk_field_presence(records, input):
    talk_requested = input.options.get('talk_required_fields', [])
    if not isinstance(talk_requested, list) or len(talk_requested) > 8 or any(not isinstance(key, str) for key in talk_requested):
        raise Rejected('invalid-required-fields', 'required_fields needs up to eight names')
    required = frozenset(talk_requested)
    if not required:
        return records
    supported = frozenset(('expected_turnout', 'booking_lead_minutes', 'translation_capacity', 'seating_delay_minutes'))
    if not required <= supported:
        raise Rejected('invalid-required-fields', 'only known operational fields can be required')
    return tuple(course_slot for course_slot in records if all(course_slot.get(key) is not None for key in required))
