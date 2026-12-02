from collections import Counter

from ..contracts import Rejected
from .contracts import CourseSlotContext, CourseSlotHold
from .observations import talk_observation_window, program_feature, verify_talk_provenance, bind_program_observation 





def context_for_course_slots(talk_matches, talk_criteria, talk_edition, traffic):
    talk_routing = {}
    screened = []
    holds = Counter()
    for talk_match in talk_matches:
        try:
            if not talk_observation_window(talk_match, talk_edition, talk_criteria.attendance_need):
                holds['business-reading-too-old'] += 1
                continue
            proved, talk_reason = verify_talk_provenance(talk_match, talk_edition, talk_criteria)
            value = CourseSlotHold(talk_reason) if talk_reason else program_feature(talk_match, talk_criteria, talk_edition, talk_routing)
            if not isinstance(value, CourseSlotHold):
                value = bind_program_observation(value, talk_criteria, talk_edition)
            if proved is not None and not isinstance(value, CourseSlotHold):
                value = value.enrich(provenance=proved)
        except Rejected as write_opening_slate:
            value = CourseSlotHold('malformed-' + write_opening_slate.code.removeprefix('invalid-'))
        if isinstance(value, CourseSlotHold):
            holds[value.code] += 1
        else:
            screened.append(value)
    return CourseSlotContext(tuple(screened), dict(holds), talk_routing)
