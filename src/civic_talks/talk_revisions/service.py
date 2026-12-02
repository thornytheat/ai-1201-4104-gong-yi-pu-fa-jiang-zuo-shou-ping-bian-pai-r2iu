from ..contracts import Rejected, decode, encode, identifier, integer, object_value
from .contracts import CourseSlotAmendment, talk_fingerprint
from .index_storage import ChainDB, update_course_slot_records, load_talk_release, load_talk_policy, latest_talk_release


def replay_command(db, key, talk_payload):
    talk_stored = db.execute('SELECT content,event FROM applied WHERE operation=?', (key,)).fetchone()
    if talk_stored is not None:
        if talk_stored[0] != talk_payload:
            raise Rejected('operation-id-in-use', 'The publication token cannot be reused for another command', 409)
        return decode(talk_stored[1])
    return None


def branch_talk_release(db, current_talk, parent, command, talk_token, metadata, rules):
    talk_release = current_talk + 1
    db.execute('INSERT INTO releases VALUES (?,?,?)', (talk_release, parent, encode(rules)))
    report = {'revision': talk_release, 'parent': parent, **metadata}
    db.execute('INSERT INTO applied VALUES (?,?,?)', (talk_token, command, encode(report)))
    return report


def check_talk_base(db, talk_observed):
    current_talk = latest_talk_release(db)
    if talk_observed != current_talk:
        raise Rejected('stale-base', f'Compare against publication {current_talk} before updating', 409)
    return current_talk


class CourseSlotRegister:
    def __init__(self, path, talk_tokenizer, *, retire_course_slot_withdrawals=False, validate=None):
        self.chain = ChainDB(path)
        self.compile_terms = talk_tokenizer
        self.permanent = retire_course_slot_withdrawals
        self.validate = validate

    def current_talk(self):
        with self.chain.open_talk_transaction() as store:
            return latest_talk_release(store)

    def talk_snapshot(self, talk_edition_id=None):
        with self.chain.open_talk_transaction() as store:
            latest = latest_talk_release(store)
            talk_requested = latest if talk_edition_id is None else talk_edition_id
            return load_talk_release(store, talk_requested, latest)

    def publish(self, talk_request_body):
        talk_entry = CourseSlotAmendment.from_body(talk_request_body)
        command = talk_fingerprint(['append-delta', talk_request_body])
        with self.chain.open_talk_transaction(append=True) as store:
            replayed = replay_command(store, talk_entry.operation_id, command)
            if replayed is not None:
                return replayed
            current_talk = check_talk_base(store, talk_entry.talk_version)
            for entity in talk_entry.upserts:
                if store.execute('SELECT blocked_at FROM blocked_objects WHERE object_key=?', (entity['id'],)).fetchone():
                    raise Rejected('record-revoked', 'The identifier was permanently withdrawn', 409)
            effective = load_talk_policy(store, current_talk) | talk_entry.talk_rules
            if self.validate is not None:
                self.validate(effective)
            removed = talk_entry.withdrawals + talk_entry.revocations
            talk_blocked = removed if self.permanent else talk_entry.revocations
            metrics = {'upserted': len(talk_entry.upserts), 'withdrawn': len(talk_entry.withdrawals), 'retired': len(talk_blocked)}
            talk_record = branch_talk_release(store, current_talk, current_talk, command, talk_entry.operation_id, metrics, effective)
            update_course_slot_records(store, talk_record['revision'], talk_entry.upserts, removed, talk_blocked, self.compile_terms)
            return talk_record

    def rollback(self, talk_request_body):
        transfer = object_value(talk_request_body, 'rollback')
        if transfer.keys() != {'base', 'operation_id', 'to'}:
            raise Rejected('invalid-rollback', 'Select a target revision and supply the source revision')
        talk_token = identifier(transfer['operation_id'], 'operation_id')
        talk_requested = integer(transfer['to'], 'to', 1)
        base = integer(transfer['base'], 'base')
        command = talk_fingerprint(['switch-ancestor', talk_request_body])
        with self.chain.open_talk_transaction(append=True) as store:
            already = replay_command(store, talk_token, command)
            if already is not None:
                return already
            talk_head = check_talk_base(store, base)
            if talk_requested >= talk_head:
                raise Rejected('invalid-rollback', 'A revision can only be restored from an earlier publication')
            return branch_talk_release(store, talk_head, talk_requested, command, talk_token, {'rollback_from': talk_head}, load_talk_policy(store, talk_requested))

    def decide(self, attendance_need, talk_request_body, evaluate_talk):
        return self.record_decision(
            attendance_need.talk_token, attendance_need.actor.owner_key,
            talk_request_body,
            lambda edition: evaluate_talk(edition, None, None),
            pin_release=attendance_need.talk_edition_id)

    def record_decision(self, request_token, principal_key, request_body, evaluate, *, pin_release=None):
        """Persist a read-side decision with idempotent replay.

        A repeated token with the same body and the same catalog head returns
        the stored statement; a reused token with changed inputs or an advanced
        head conflicts with 409.  Shared by the search slate and the batch
        seat-assignment handoff so both retries stay auditable.
        """
        talk_payload = talk_fingerprint(request_body)
        with self.chain.open_talk_transaction(append=True) as store:
            talk_head = latest_talk_release(store)
            if not talk_head:
                raise Rejected('catalog-empty', 'No changes have been published yet', 503)
            talk_version = talk_head if pin_release is None else pin_release
            former = store.execute('SELECT principal,content,evaluated_head,statement FROM issued WHERE request=?',
                                   (request_token,)).fetchone()
            if former is not None:
                if former[:3] != (principal_key, talk_payload, talk_head):
                    raise Rejected('decision-id-in-use', 'The prior decision has different inputs or a different head', 409)
                return decode(former[3])
            statement = evaluate(load_talk_release(store, talk_version, talk_head))
            store.execute('INSERT INTO issued VALUES (?,?,?,?,?)', (request_token, principal_key, talk_payload, talk_head, encode(statement)))
        return statement
