from dataclasses import dataclass
from hashlib import sha256

from ..contracts import Rejected, encode, identifier, integer, object_value, words


@dataclass(frozen=True)
class CourseSlotAmendment:
    talk_version: int
    operation_id: str
    upserts: tuple[dict, ...]
    withdrawals: tuple[str, ...]
    revocations: tuple[str, ...]
    talk_rules: dict

    @classmethod
    def from_body(cls, talk_request_body):
        talk_request_body = object_value(talk_request_body, 'publication')
        unknown = talk_request_body.keys() - {'base', 'operation_id', 'upsert', 'remove', 'ban', 'settings'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported publication fields: ' + ', '.join(sorted(unknown)))
        course_slot_records = talk_request_body.get('upsert', [])
        if not isinstance(course_slot_records, list) or len(course_slot_records) > 3000:
            raise Rejected('invalid-rows', 'upsert must be a list of at most 3000 records')
        if any(not isinstance(course_slot, dict) for course_slot in course_slot_records):
            raise Rejected('invalid-rows', 'each row must be an object')
        talk_options = tuple(identifier(course_slot.get('id'), 'id') for course_slot in course_slot_records)
        withdrawn = tuple(identifier(key, 'remove') for key in words(talk_request_body.get('remove', []), 'remove'))
        banned = tuple(identifier(key, 'ban') for key in words(talk_request_body.get('ban', []), 'ban'))
        all_ids = (*talk_options, *withdrawn, *banned)
        if len(all_ids) != len(set(all_ids)):
            raise Rejected('overlapping-publication', 'an identifier may appear only once in an amendment')
        talk_rules = object_value(talk_request_body.get('settings', {}), 'settings')
        if not all_ids and not talk_rules:
            raise Rejected('empty-publication', 'an amendment requires at least one change')
        if any(key.startswith('_') for key in talk_rules):
            raise Rejected('invalid-settings', 'internal settings are reserved')
        for course_slot in course_slot_records:
            if any(key.startswith('_') for key in course_slot):
                raise Rejected('invalid-rows', 'internal row fields are reserved')
        return cls(integer(talk_request_body.get('base'), 'base'), identifier(talk_request_body.get('operation_id'), 'operation_id'),
                   tuple(course_slot_records), withdrawn, banned, talk_rules)


def talk_fingerprint(value):
    return sha256(encode(value).encode()).hexdigest()
