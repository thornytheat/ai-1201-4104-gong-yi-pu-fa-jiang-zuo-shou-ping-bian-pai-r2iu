from collections import Counter

from ..contracts import Rejected
from .contracts import CourseSlotSelection
from .selection import talk_timing_eligible, talk_readiness_threshold, talk_relevance_floor, select_talk_matches, validate_talk_score, tie_policy, talk_unique_matches, plan_attendance_priority


def order_talk_matches(talk_context, talk_query, talk_rules):
    valid = []
    talk_omitted = Counter()
    talk_threshold = talk_relevance_floor(talk_query, talk_rules)
    clearance = talk_readiness_threshold(talk_query.attendance_need.options)
    for talk_match in talk_unique_matches(talk_context.talk_matches):
        write_opening_slate = validate_talk_score(talk_match)
        if write_opening_slate:
            talk_omitted[write_opening_slate] += 1
        elif not talk_timing_eligible(talk_match, talk_query):
            talk_omitted['older-than-requested-observation'] += 1
        elif clearance is not None and (talk_match.talk_signals.get('program_clearance_quantity') or 0) < clearance:
            talk_omitted['requested-clearance-unavailable'] += 1
        elif talk_match.talk_score < talk_threshold:
            talk_omitted['insufficient-relevance'] += 1
        else:
            talk_option = plan_attendance_priority(talk_match, talk_query, talk_rules)
            if talk_option.talk_signals.get('talk_outside_preference'):
                talk_omitted['talk-request-preference'] += 1
            else:
                valid.append(talk_option)
    limit = talk_query.attendance_need.limit
    if not valid:
        return CourseSlotSelection((), dict(talk_omitted), ('no-eligible-candidates',), talk_context.talk_decision)
    talk_outcome = select_talk_matches(valid, talk_query, talk_rules, talk_context.talk_decision, limit)
    talk_priority = tie_policy(talk_query, talk_rules)
    found = talk_outcome.found
    if talk_priority == 'freshest' and len(found) > 1 and len({talk_match.talk_signals['program_priority_score'] for talk_match in found}) == 1:
        found = tuple(sorted(found, key=lambda talk_match: (-talk_match.course_slot['_revision'], talk_match.key)))
    returned = {talk_match.key for talk_match in found}
    talk_eligible = {talk_match.key for talk_match in valid}
    if len(returned) != len(talk_outcome.found) or len(returned) > limit or not returned <= talk_eligible:
        raise Rejected('invalid-selection-set', 'selection violated uniqueness, capacity or eligibility', 500)
    talk_omitted.update(talk_outcome.holds)
    return CourseSlotSelection(found, dict(talk_omitted), talk_outcome.notes, talk_outcome.route)
