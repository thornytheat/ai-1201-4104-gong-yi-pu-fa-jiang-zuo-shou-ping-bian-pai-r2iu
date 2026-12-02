from collections import Counter

from .contracts import CourseSlotScreening
from .conditions import check_talk_eligibility 


def visible_course_slots(talk_edition, talk_query):
    return talk_edition.course_slot_records, {}


def review_talk_match(talk_match, talk_query, talk_rules):
    return check_talk_eligibility(talk_match.course_slot, talk_query, talk_rules)


def screen_course_slots(talk_matches, talk_query, talk_rules):
    talk_rejections = Counter()
    talk_eligible_pool = []
    for talk_match in talk_matches:
        talk_verdict = review_talk_match(talk_match, talk_query, talk_rules)
        if talk_verdict.usable:
            talk_eligible_pool.append(talk_match.enrich(program_clearance_quantity=talk_verdict.quantity, checks=talk_verdict.details))
        else:
            talk_rejections[talk_verdict.code] += 1
    return CourseSlotScreening(tuple(talk_eligible_pool), dict(talk_rejections))


def talk_eligibility_summary(talk_result):
    return {'eligible': len(talk_result.talk_eligible), 'excluded': sum(talk_result.talk_rejections.values()),
            'reason_codes': tuple(sorted(talk_result.talk_rejections))}
