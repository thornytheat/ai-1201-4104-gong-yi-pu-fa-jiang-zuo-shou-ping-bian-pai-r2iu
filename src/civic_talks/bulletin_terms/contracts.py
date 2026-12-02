from dataclasses import dataclass
from collections import Counter
import math
import re
import unicodedata

from ..contracts import CourseSlotMatch, Rejected

INDEXABLE = ('lecture_title', 'course_slot_terms', 'course_slot_facets', 'text', 'channel')


def talk_terms(text):
    talk_tokens = unicodedata.normalize('NFKC', text).casefold()
    return tuple(re.findall(r"[^\W_]+(?:[-’'./][^\W_]+)*", talk_tokens))


def index_course_slot(raw):
    counter = Counter()
    for field in INDEXABLE:
        value = raw.get(field, '')
        if isinstance(value, str) and len(value) <= 16_000:
            counter.update(talk_terms(value))
        elif isinstance(value, list) and len(value) <= 100:
            for phrase in value:
                if isinstance(phrase, str) and len(phrase) <= 240:
                    counter.update(talk_terms(phrase))
    return counter


@dataclass(frozen=True)
class CourseSlotRecall:
    talk_matches: tuple[CourseSlotMatch, ...]
    indexed: int
    malformed: int


@dataclass(frozen=True)
class CourseSlotIndex:
    course_slot_records: dict[str, dict]
    talk_terms: dict[str, dict[str, int]]
    lengths: dict[str, int]
    bad: int

    @classmethod
    def talk_scope(cls, course_slot_records, postings):
        valid = {course_slot['id']: course_slot for course_slot in course_slot_records if isinstance(course_slot.get('lecture_title'), str) and course_slot['lecture_title'].strip()}
        masked = {}
        lengths = dict.fromkeys(valid, 0)
        for word, frequency in postings.items():
            talk_visible = {key: count for key, count in frequency.items() if key in valid}
            if talk_visible:
                masked[word] = talk_visible
                for key, count in talk_visible.items():
                    lengths[key] += count
        return cls(valid, masked, lengths, len(course_slot_records) - len(valid))


def permitted_sources(course_slot_records, talk_criteria, talk_rules):
    talk_requested = talk_criteria.attendance_need.options.get('course_slot_sources')
    known = talk_rules.get('course_slot_sources')
    if known is not None and (not isinstance(known, list) or any(not isinstance(value, str) for value in known)):
        raise Rejected('invalid-sources', 'published sources must be a list of names')
    if talk_requested is not None and (not isinstance(talk_requested, list) or any(not isinstance(value, str) for value in talk_requested)):
        raise Rejected('invalid-sources', 'sources must be a list of names')
    if talk_requested is not None and known is not None and not set(talk_requested) <= set(known):
        raise Rejected('unregistered-source', 'requested source is outside the catalog')
    if talk_requested is None:
        return course_slot_records
    selected = set(talk_requested)
    return tuple(course_slot for course_slot in course_slot_records if course_slot.get('course_slot_publisher', 'operations') in selected)


def checked_talk_matches(collected):
    seen = set()
    for match in collected:
        if match.key in seen:
            raise Rejected('duplicate-candidate', 'multiple recall results used the same key', 500)
        if not math.isfinite(match.talk_score) or match.talk_score < 0:
            raise Rejected('invalid-candidate-score', 'recall produced an invalid score', 500)
        seen.add(match.key)
        yield match
