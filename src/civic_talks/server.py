from dataclasses import dataclass
from functools import partial
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import os
import sqlite3

from .contracts import CourseSlotReader, Rejected, decode, encode, identifier, object_value, words
from .portal import TALK_EXPOSURE_ENABLED, TALK_LOOKUP

TALK_PUBLISH = '/api/releases'
TALK_REVERT = '/api/rollbacks'
TALK_ASSIGN = '/api/talks/seat-assignments'
EXPOSURE_PATH = '/api/exposures'
MAX_BODY = 2 * 1024 * 1024


@dataclass(frozen=True)
class Credentials:
    operator: str
    readers: tuple[tuple[str, CourseSlotReader], ...]

    @classmethod
    def from_environment(cls):
        reader_keys = object_value(decode(os.environ.get('SERVICE_ACCOUNTS') or '{}'), 'SERVICE_ACCOUNTS')
        pairs = []
        admin = os.environ.get('SERVICE_ADMIN_KEY', '')
        for key, talk_rules in reader_keys.items():
            if not key or not key.isascii() or key == admin:
                raise Rejected('invalid-credentials', 'reader keys must be ASCII, distinct, and non-empty')
            account = object_value(talk_rules, 'reader settings')
            actor = CourseSlotReader(identifier(account.get('subject'), 'reader subject'), words(account.get('roles', []), 'reader roles'))
            pairs.append((key, actor))
        if not admin.isascii():
            raise Rejected('invalid-credentials', 'operator key must be ASCII')
        return cls(admin, tuple(pairs))

    def identify(self, header):
        if not header:
            return CourseSlotReader()
        flavor, _, secret = header.partition(' ')
        if flavor.lower() == 'bearer' and secret and secret.isascii():
            if self.operator and compare_digest(secret, self.operator):
                return CourseSlotReader('operator', ('public',), True)
            for key, actor in self.readers:
                if compare_digest(secret, key):
                    return actor
        raise Rejected('invalid-token', 'a valid bearer credential is required', 401)


def routes():
    talk_channels = {'GET': ['/healthz', '/routes'], 'POST': [TALK_LOOKUP, TALK_ASSIGN, TALK_PUBLISH, TALK_REVERT]}
    if TALK_EXPOSURE_ENABLED:
        talk_channels['POST'].append(EXPOSURE_PATH)
    return talk_channels


class Handler(BaseHTTPRequestHandler):
    server_version = 'CatalogService/1.0'

    def __init__(self, *args, portal, credentials, **kwargs):
        self.portal = portal
        self.credentials = credentials
        super().__init__(*args, **kwargs)

    def json_body(self):
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
            raise Rejected('body-length-required', 'one Content-Length is required', 411)
        try:
            length = int(self.headers['Content-Length'])
        except ValueError as exc:
            raise Rejected('invalid-body-length', 'Content-Length must be a number', 400) from exc
        if not 0 < length <= MAX_BODY:
            raise Rejected('body-too-large', 'request size is outside the JSON body limit', 413)
        if self.headers.get_content_type() != 'application/json':
            raise Rejected('json-required', 'use Content-Type: application/json', 415)
        value = self.rfile.read(length)
        if len(value) != length:
            raise Rejected('incomplete-body', 'request body ended prematurely', 400)
        try:
            return decode(value.decode('utf-8'))
        except Rejected:
            raise
        except (ValueError, RecursionError) as exc:
            raise Rejected('invalid-json', 'body is not a valid UTF-8 JSON document', 400) from exc

    def send_json(self, status, value):
        talk_request_body = encode(value).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(talk_request_body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(talk_request_body)

    def do_GET(self):
        self.dispatch('GET')

    def do_POST(self):
        self.dispatch('POST')

    def dispatch(self, method):
        try:
            path = urlsplit(self.path).path
            if path not in routes()[method]:
                raise Rejected('unknown-route', 'route is unavailable', 404)
            actor = self.credentials.identify(self.headers.get('Authorization'))
            if method == 'GET':
                talk_response = self.portal.health() if path == '/healthz' else {'routes': routes()}
            else:
                mutates = path not in (TALK_LOOKUP, TALK_ASSIGN)
                if mutates and not actor.administrator:
                    raise Rejected('operator-required', 'this route requires the operator key', 403)
                data = self.json_body()
                if path == TALK_LOOKUP:
                    talk_response = self.portal.search(data, actor)
                elif path == TALK_ASSIGN:
                    talk_response = self.portal.assign_seats(data, actor)
                elif path == TALK_PUBLISH:
                    talk_response = self.portal.talk_registry.publish(data)
                elif path == TALK_REVERT:
                    talk_response = self.portal.talk_registry.rollback(data)
                else:
                    talk_response = self.portal.talk_registry.exposure(data)
            self.send_json(200, talk_response)
        except Rejected as error:
            self.send_json(error.status, {'error': error.code, 'message': str(error)})
        except TimeoutError:
            self.send_json(408, {'error': 'request-timeout', 'message': 'request did not arrive in time'})
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            self.send_json(503, {'error': 'database-busy', 'message': 'retry using the same operation identifier'})

    def setup(self):
        self.request.settimeout(10)
        super().setup()


def make_server(portal, host='127.0.0.1', port=0, credentials=None):
    keys = Credentials.from_environment() if credentials is None else credentials
    return ThreadingHTTPServer((host, port), partial(Handler, portal=portal, credentials=keys))
