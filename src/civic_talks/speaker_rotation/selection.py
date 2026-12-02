from collections import Counter
import math

from ..contracts import Rejected, finite, integer
from .contracts import CourseSlotSelection, CourseSlotMerit


def top(talk_scored):
    return sorted(talk_scored, key=lambda talk_entry: (-talk_entry[0], talk_entry[1].key))


def talk_unique_matches(talk_matches):
    lookup = {}
    for talk_match in talk_matches:
        previous = lookup.get(talk_match.key)
        if previous is None or talk_match.talk_score > previous.talk_score:
            lookup[talk_match.key] = talk_match
    return list(lookup.values())


def quality(talk_match):
    relevant = CourseSlotMerit.of(talk_match)
    return (relevant.relevance / (1 + relevant.relevance), relevant.situation,
            math.log1p(relevant.available) / 7)


def scaled(talk_score, talk_match):
    return talk_match.enrich(program_priority_score=round(talk_score, 8))


def label(course_slot, key, default):
    raw = course_slot.get(key, default)
    return raw if isinstance(raw, str) and raw.strip() else default


def validate_talk_score(talk_match):
    if isinstance(talk_match.talk_score, bool) or not isinstance(talk_match.talk_score, (int, float)) or not math.isfinite(talk_match.talk_score) or talk_match.talk_score < 0:
        return 'invalid-relevance'
    strength = talk_match.talk_signals.get('program_observed_value')
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength):
        return 'unusable-context-value'
    return None


def tie_policy(talk_query, talk_rules):
    preference = talk_query.attendance_need.options.get('tie_priority', 'stable-id')
    if preference not in ('stable-id', 'freshest'):
        raise Rejected('invalid-tie-priority', 'tie_priority must specify stable-id or freshest')
    return preference


def talk_relevance_floor(talk_query, talk_rules):
    if 'minimum_relevance' not in talk_query.attendance_need.options:
        return 0.0
    return finite(talk_query.attendance_need.options['minimum_relevance'], 'minimum_relevance', 0, 1_000_000)


def group(talk_match):
    return label(talk_match.course_slot, 'course_slot_group', talk_match.key)


def slate_utility(talk_option, selected, talk_rules):
    relevance, talk_context, _ = quality(talk_option)
    category = group(talk_option)
    same = sum(group(talk_match) == category for talk_match in selected)
    novelty = finite(talk_rules.get('diversity_weight', 0.35), 'diversity_weight', 0, 2)
    return 0.65 * relevance + 0.35 * talk_context - novelty * same


def select_talk_matches(talk_matches, talk_query, talk_rules, talk_routing, limit):
    group_limit = integer(talk_rules.get('max_family', 2), 'max_family', 1, 30)
    reserve = min(limit, integer(talk_rules.get('reserve_new', 1), 'reserve_new', maximum=30))
    avoid = talk_query.attendance_need.options.get('avoid', [])
    if not isinstance(avoid, list) or any(not isinstance(value, str) for value in avoid):
        raise Rejected('invalid-avoid-list', 'avoid must list recently shown identifiers')
    pool = [talk_match for talk_match in talk_matches if talk_match.key not in avoid]
    talk_counts, talk_result = Counter(), []
    while pool and len(talk_result) < limit:
        permitted = [talk_match for talk_match in pool if talk_counts[group(talk_match)] < group_limit]
        if not permitted:
            break
        remaining_new = reserve - sum(talk_match.talk_signals.get('newcomer') is True for talk_match in talk_result)
        newcomers = [talk_match for talk_match in permitted if talk_match.talk_signals.get('newcomer') is True]
        required = newcomers if len(talk_result) + remaining_new >= limit and remaining_new > 0 and newcomers else permitted
        talk_score, winner = top((slate_utility(talk_match, talk_result, talk_rules), talk_match) for talk_match in required)[0]
        talk_result.append(scaled(talk_score, winner))
        talk_counts[group(winner)] += 1
        pool.remove(winner)
    holds = {'seen-recently': sum(talk_match.key in avoid for talk_match in talk_matches)}
    holds['family-quota'] = sum(talk_counts[group(talk_match)] >= group_limit for talk_match in pool)
    notes = ['group-rotation']
    if sum(talk_match.talk_signals.get('newcomer') is True for talk_match in talk_result) < reserve:
        notes.append('newcomer-shortfall')
    return CourseSlotSelection(tuple(talk_result), {key: count for key, count in holds.items() if count}, tuple(notes), talk_routing)


def plan_attendance_priority(talk_match, talk_query, talk_rules):
    talk_recorded = talk_match.talk_signals.get('available_supported_seats')
    if talk_recorded is None:
        return talk_match
    preference = talk_query.attendance_need.options.get('plan_attendance_preference')
    if preference is None:
        return talk_match
    wanted = finite(preference, 'plan_attendance_preference', 0, 1_000_000)
    direction = -1
    deviation = direction * (talk_recorded - wanted)
    if deviation > 0:
        return talk_match.enrich(talk_outside_preference=True)
    relative = min(1.0, -deviation / max(1, wanted))
    return talk_match.enrich(talk_outside_preference=False,
                      talk_relative_preference=round(relative, 4))



def talk_timing_eligible(talk_record, talk_criteria):
    latest = talk_criteria.attendance_need.options.get('talk_computed_after')
    if latest is None:
        return True
    talk_threshold = integer(latest, 'talk_computed_after', talk_minimum=1)
    if talk_threshold > talk_criteria.attendance_need.talk_as_of:
        raise Rejected('future-ranking-cutoff', 'ranking freshness cutoff cannot be after the request')
    talk_stamp = talk_record.course_slot.get('plan_attendance_updated_at')
    if not isinstance(talk_stamp, int):
        return False
    talk_observed = integer(talk_stamp, 'plan_attendance_updated_at')
    return talk_threshold <= talk_observed <= talk_criteria.attendance_need.talk_as_of


def talk_readiness_threshold(options):
    value = options.get('talk_minimum_clearance')
    if value is None:
        return None
    return finite(value, 'talk_minimum_clearance', 0, 100_000)
