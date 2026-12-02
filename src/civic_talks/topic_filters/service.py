from ..contracts import Rejected
from .contracts import AttendanceNeedQuery, allow_required_terms, read_attendance_need, review_areas, start
from .formulation import apply, dictionary


def review_program_dictionary(talk_rules):
    dictionary(talk_rules)
    review_areas(talk_rules)
    allow_required_terms(frozenset(), talk_rules)


def parse_talk_query(attendance_need, talk_rules):
    talk_draft, required = start(attendance_need, talk_rules)
    apply(talk_draft, attendance_need, talk_rules)
    allowed = review_areas(talk_rules)
    allow_required_terms(required, talk_rules)
    if talk_draft.talk_area and allowed and talk_draft.talk_area not in allowed:
        raise Rejected('unknown-area', f'{talk_draft.talk_area} is outside published coverage')
    if not talk_draft.talk_terms and not talk_draft.write_opening_slate:
        raise Rejected('empty-terms', 'query contains no searchable terms')
    unique_terms = tuple(dict.fromkeys(talk_draft.talk_terms))
    if len(unique_terms) > 48:
        raise Rejected('too-many-terms', 'at most 48 distinct search terms are allowed')
    return AttendanceNeedQuery(attendance_need, unique_terms, talk_draft.talk_area, talk_draft.talk_minimum, required,
                       tuple(talk_draft.talk_changes), talk_draft.endpoints, talk_draft.followup, talk_draft.write_opening_slate, read_attendance_need(attendance_need.options))
