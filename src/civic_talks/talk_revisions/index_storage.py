from collections import defaultdict
from contextlib import contextmanager, closing
from pathlib import Path
import sqlite3

from ..contracts import Rejected, CourseSlotEdition, decode, encode


SCHEMA = """
CREATE TABLE IF NOT EXISTS releases (release INTEGER PRIMARY KEY, base INTEGER, policy TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisions_by_key (
  release INTEGER NOT NULL, object_key TEXT NOT NULL, data TEXT,
  PRIMARY KEY(release,object_key)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS terms_by_revision (
  release INTEGER NOT NULL, object_key TEXT NOT NULL, term TEXT NOT NULL, frequency INTEGER NOT NULL,
  PRIMARY KEY(release,object_key,term)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS blocked_objects (object_key TEXT PRIMARY KEY, blocked_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS latest_objects (object_key TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS applied (
  operation TEXT PRIMARY KEY, content TEXT NOT NULL, event TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS issued (
  request TEXT PRIMARY KEY, principal TEXT NOT NULL, content TEXT NOT NULL,
  evaluated_head INTEGER NOT NULL, statement TEXT NOT NULL
);
INSERT OR IGNORE INTO releases VALUES (0, NULL, '{}');
"""


class ChainDB:
    def __init__(self, location):
        self.location = Path(location)
        self.location.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.location)) as db:
            db.execute('PRAGMA journal_mode = WAL').fetchone()
            db.executescript(SCHEMA)

    @contextmanager
    def open_talk_transaction(self, append=False):
        with closing(sqlite3.connect(self.location, isolation_level=None, timeout=5)) as connection:
            connection.execute('BEGIN IMMEDIATE' if append else 'BEGIN DEFERRED')
            with connection:
                yield connection


def latest_talk_release(db):
    return db.execute('SELECT release FROM releases ORDER BY release DESC LIMIT 1').fetchone()[0]


def load_talk_policy(db, talk_version):
    fields = db.execute('SELECT policy FROM releases WHERE release = ?', (talk_version,)).fetchone()
    if fields is None:
        raise Rejected('unknown-revision', 'No publication matches the requested revision', 404)
    return decode(fields[0])


def update_course_slot_records(db, talk_edition_id, modifications, removed, talk_blocked, codec):
    for entity in modifications:
        key = entity['id']
        data = entity | {'_revision': talk_edition_id}
        talk_request_body = encode(data)
        db.execute('INSERT INTO revisions_by_key VALUES (?,?,?)', (talk_edition_id, key, talk_request_body))
        db.execute('INSERT OR REPLACE INTO latest_objects VALUES (?,?)', (key, talk_request_body))
        db.executemany('INSERT INTO terms_by_revision VALUES (?,?,?,?)',
                       ((talk_edition_id, key, term, value) for term, value in codec(data).items()))
    db.executemany('INSERT INTO revisions_by_key VALUES (?,?,NULL)', ((talk_edition_id, key) for key in removed))
    db.executemany('INSERT OR IGNORE INTO blocked_objects VALUES (?,?)', ((key, talk_edition_id) for key in talk_blocked))


CURRENT_KEYS = """
WITH RECURSIVE lineage(release) AS (
    SELECT ? UNION ALL
    SELECT base FROM releases JOIN lineage USING (release) WHERE base IS NOT NULL
), revisions AS (
    SELECT object_key, MAX(release) AS release
    FROM revisions_by_key JOIN lineage USING (release)
    WHERE object_key NOT IN (SELECT object_key FROM blocked_objects)
    GROUP BY object_key
), surviving AS (
    SELECT object_key, release, data FROM revisions JOIN revisions_by_key USING (object_key,release)
    WHERE data IS NOT NULL
)
"""


def load_talk_release(db, talk_number, talk_head_version):
    rules = load_talk_policy(db, talk_number)
    data = db.execute(CURRENT_KEYS + 'SELECT data FROM surviving ORDER BY object_key', (talk_number,))
    course_slot_records = tuple(decode(blob) for (blob,) in data)
    inverted = defaultdict(dict)
    tokens = db.execute(CURRENT_KEYS + 'SELECT term,object_key,frequency FROM surviving JOIN terms_by_revision USING(object_key,release)', (talk_number,))
    for term, key, frequency in tokens:
        inverted[term][key] = frequency
    valid = {key: decode(blob) for key, blob in db.execute('SELECT object_key,data FROM latest_objects')}
    return CourseSlotEdition(talk_number, talk_head_version, rules, course_slot_records, dict(inverted), valid, load_talk_policy(db, talk_head_version))
