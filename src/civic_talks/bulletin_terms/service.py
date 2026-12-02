from .contracts import CourseSlotRecall, CourseSlotIndex, checked_talk_matches, index_course_slot as index_course_slot, permitted_sources
from .matching import talk_field_presence, cap, find_course_slots, course_slot_sources


def retrieve_course_slots(talk_criteria, talk_edition, visible_course_slots):
    talk_scope = permitted_sources(visible_course_slots, talk_criteria, talk_edition.talk_rules)
    talk_options = course_slot_sources(talk_scope, talk_criteria.attendance_need, talk_edition.talk_rules)
    talk_index = CourseSlotIndex.talk_scope(talk_field_presence(talk_options, talk_criteria.attendance_need), talk_edition.postings)
    if talk_criteria.write_opening_slate:
        return CourseSlotRecall((), len(talk_index.course_slot_records), talk_index.bad)
    talk_options = find_course_slots(talk_criteria, talk_index, talk_edition.talk_rules)
    talk_verified = tuple(checked_talk_matches(talk_options))
    return CourseSlotRecall(talk_verified[:cap(talk_edition.talk_rules)], len(talk_index.course_slot_records), talk_index.bad)
