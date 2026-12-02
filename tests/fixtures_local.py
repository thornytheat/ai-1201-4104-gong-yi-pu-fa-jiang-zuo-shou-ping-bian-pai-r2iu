from tempfile import TemporaryDirectory
import json
from pathlib import Path
from unittest import TestCase

from civic_talks.contracts import CourseSlotReader, AttendanceNeed
from civic_talks.portal import CourseSlotDesk
from civic_talks.topic_filters.service import parse_talk_query

SAMPLE = Path(__file__).resolve().parents[1] / 'sample_data' / 'field_catalog.json'


class CatalogCase(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'catalog.state'
        self.portal = CourseSlotDesk(self.path)
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.request = self.sample['request']
        self.talk_as_of = self.request['at']
        self.reader = CourseSlotReader('default-reader', ('public',))
        self.portal.seed(SAMPLE)
        self.talk_edition = self.portal.talk_registry.talk_snapshot()
        self.first = self.sample['initial']['upsert'][0]

    def talk_request_body(self, **talk_changes):
        original = dict(self.request)
        for external, internal in (('query', 'talk_query_value'), ('at', 'talk_as_of'), ('revision', 'talk_edition_id')):
            if internal in talk_changes:
                talk_changes[external] = talk_changes.pop(internal)
        if 'options' in talk_changes:
            talk_changes['options'] = original['options'] | talk_changes['options']
        return original | talk_changes

    def parse_talk_query(self, **talk_changes):
        return parse_talk_query(AttendanceNeed.from_body(self.talk_request_body(**talk_changes), self.reader), self.talk_edition.talk_rules)

    def perform(self, **talk_changes):
        return self.portal.search(self.talk_request_body(**talk_changes), self.reader)

    def amend_talk(self, talk_edition_id=1, **talk_changes):
        if 'talk_rules' in talk_changes:
            talk_changes['settings'] = talk_changes.pop('talk_rules')
        return self.portal.talk_registry.publish({'base': talk_edition_id, 'operation_id': f'change-{talk_edition_id}'} | talk_changes)

    def talk_record(self, talk_position=0):
        key = self.sample['initial']['upsert'][talk_position]['id']
        return next(course_slot for course_slot in self.talk_edition.course_slot_records if course_slot['id'] == key)
