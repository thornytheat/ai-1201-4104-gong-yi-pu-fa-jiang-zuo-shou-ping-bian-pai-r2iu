from dataclasses import replace
from pathlib import Path

from .contracts import AttendanceNeed, decode
from .talk_revisions.service import CourseSlotRegister
from .topic_filters.service import parse_talk_query, review_program_dictionary
from .bulletin_terms.service import index_course_slot, retrieve_course_slots
from .seat_windows.service import screen_course_slots, visible_course_slots
from .lecture_recency.service import context_for_course_slots
from .speaker_rotation.service import order_talk_matches
from .opening_slate.service import write_opening_slate
from .seat_assignments.contracts import parse_assignment_batch
from .seat_assignments.service import build_plan, format_handoff

TITLE = '公益普法讲座首屏编排'
PACKAGE = 'civic_talks'
TALK_LOOKUP = '/api/talks/frontpage'
TALK_EXPOSURE_ENABLED = False


class CourseSlotDesk:
    def __init__(self, path):
        self.talk_registry = CourseSlotRegister(path, index_course_slot, retire_course_slot_withdrawals=False, validate=check_talk_publication)

    def health(self):
        talk_edition_id = self.talk_registry.current_talk()
        return {'service': PACKAGE, 'status': 'ready' if talk_edition_id else 'waiting-for-catalog', 'release': talk_edition_id}

    def seed(self, path):
        bundle = decode(Path(path).read_text(encoding='utf-8'))
        return self.talk_registry.publish(bundle['initial'])

    def search(self, talk_request_body, actor):
        attendance_need = AttendanceNeed.from_body(talk_request_body, actor)

        def evaluate_talk(talk_edition, traffic, prior_talk_receipt):
            talk_query = parse_talk_query(attendance_need, talk_edition.talk_rules)

            talk_visible, talk_exclusions = visible_course_slots(talk_edition, talk_query)
            pool = retrieve_course_slots(talk_query, talk_edition, talk_visible)
            talk_eligible_pool = screen_course_slots(pool.talk_matches, talk_query, talk_edition.talk_rules)
            if talk_exclusions:
                talk_eligible_pool = replace(talk_eligible_pool, talk_rejections=talk_eligible_pool.talk_rejections | talk_exclusions)
            contextual = context_for_course_slots(talk_eligible_pool.talk_eligible, talk_query, talk_edition, traffic)
            selected = order_talk_matches(contextual, talk_query, talk_edition.talk_rules)
            return write_opening_slate(talk_edition, talk_query, pool, talk_eligible_pool, contextual, selected)

        return self.talk_registry.decide(attendance_need, talk_request_body, evaluate_talk)

    def assign_seats(self, handoff_body, actor):
        """Plan a batch resident-to-session handoff with idempotent replay.

        The decision reads the current catalog edition, so retries after a
        catalog correction (same request id, same content, unchanged head)
        return the identical sheet; an advanced head or changed body conflicts.
        """
        batch = parse_assignment_batch(handoff_body)

        def evaluate(edition):
            plan = build_plan(batch, edition.course_slot_records)
            return format_handoff(batch, plan, edition.talk_edition_id, edition.talk_head_version)

        return self.talk_registry.record_decision(
            batch.batch_id, actor.owner_key, handoff_body, evaluate)


def check_talk_publication(talk_rules):
    review_program_dictionary(talk_rules)
