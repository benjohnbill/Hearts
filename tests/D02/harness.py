"""D02 harness. Three independent observers, one Hearts API:

- Fcm records every FCM HTTP v1 call and holds data messages until flushed (the delay).
- Phone mirrors apps/android/delivery: check before display, recheck on open, report.
- The PC is the K01 client receiver with its own session, so a rejection there is
  recorded apart from the phone and from the server's delivery rows.
"""
import json
import socket
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from unittest import TestCase
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import uvicorn
from fastapi import FastAPI
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from server.access import sessions
from server.bootstrap import discover
from server.fcm import FcmTransport
from server.state import Scope, now
from tests.K03.examples import SCOPE
from tests.K09.wire import authority, folder
from tests.receiver import Loopback
from tests.receiver.client_api import ClientAPI

core = Path('contracts/core')
examples = json.loads((core / 'accepted.json').read_text())
EXPIRES = '2027-01-12T10:00:00+09:00'

ext = Path('contracts/ext/D02').resolve()
_schemas = Registry()
for _path in (ext / 'schema.json', core.resolve() / 'schema.json'):
    _schemas = _schemas.with_resource(_path.as_uri(), Resource.from_contents(json.loads(_path.read_text())))


def contract(name, value):
    """Validate a wire value against contracts/ext/D02, resolving core references."""
    Draft202012Validator({'$ref': (ext / 'schema.json').as_uri() + '#/$defs/' + name},
                         registry=_schemas).validate(value)
    return value


class Fcm(Loopback):
    """Independent FCM endpoint. Acceptance here is not arrival on the phone."""

    def __init__(self):
        self.calls = []
        self.pending = []
        self.phones = {}
        self.mode = 'deliver'
        self.expected = 'Bearer ' + uuid4().hex

    def _session(self, headers):
        return headers.get('Authorization')

    def receive(self, method, path, session, body):
        if method != 'POST' or session != self.expected or not path.endswith('/messages:send') or not body:
            return 401, {'error': {'status': 'UNAUTHENTICATED'}}
        message = body['message']
        self.calls.append(message)
        if self.mode == 'slow':
            time.sleep(1.5)
        if self.mode == 'unregistered':
            return 404, {'error': {'code': 404, 'status': 'NOT_FOUND', 'details': [
                {'@type': 'type.googleapis.com/google.firebase.fcm.v1.FcmError', 'errorCode': 'UNREGISTERED'}]}}
        if self.mode == 'unavailable':
            return 503, {'error': {'code': 503, 'status': 'UNAVAILABLE'}}
        phone = self.phones.get(message['token'])
        if self.mode == 'deliver' and phone:
            self.pending.append((phone, message['data']))
        return 200, {'name': 'projects/synthetic/messages/' + uuid4().hex}

    def flush(self):
        pending, self.pending = self.pending, []
        for phone, data in pending:
            phone.receive(data)


def contract_error(result):
    # Unreachable API has no body. Otherwise every denial is a core Error.
    if result is not None:
        Draft202012Validator({'$ref': (core.resolve() / 'schema.json').as_uri() + '#/$defs/Error'},
                             registry=_schemas).validate(result)


class Phone:
    """The surface. Displays, opens and removals are counted here, nowhere else."""

    def __init__(self, url, credential):
        self.url = url
        self.credential = credential
        self.arrivals = []
        self.displays = []
        self.opens = []
        self.lists = []
        self.visible = set()

    def call(self, method, path, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.url + path, data, method=method, headers={
            'X-Device-Session': self.credential, 'Content-Type': 'application/json', **(headers or {})})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)
        except URLError:
            return 0, None

    def report(self, reference, event):
        status, result = self.call('POST', f'/v1/fcm/wakes/{reference}/receipts', contract('Receipt', {'event': event}))
        contract('Recorded', result) if status == 200 else contract_error(result)
        return status

    def check(self, reference):
        status, result = self.call('GET', '/v1/fcm/wakes/' + reference)
        if status != 200:
            contract_error(result)
            return status
        return contract('Permitted', result) if result['reference'] == reference else 422

    def receive(self, data):
        self.arrivals.append(data)
        if set(data) == {'withdraw'}:
            self.visible.discard(data['withdraw'])
            self.report(data['withdraw'], 'withdrawn')
            return
        reference = data['reference']
        result = self.check(reference)
        if isinstance(result, dict):
            self.visible.add(reference)
            self.displays.append(reference)
            if self.report(reference, 'displayed') != 200:
                self.visible.discard(reference)  # Withdrawn between check and display.
            return
        self.visible.discard(reference)
        self.lists.append(reference)
        self.report(reference, 'suppressed' if result in (404, 409) else 'list_only')

    def open(self, reference):
        result = self.check(reference)
        if not isinstance(result, dict):
            self.visible.discard(reference)
            self.report(reference, 'suppressed')
            return None
        self.opens.append((reference, result['proposal_id'], result['proposal_revision']))
        self.report(reference, 'opened')
        return result


@contextmanager
def serve(registry):
    app = FastAPI()
    app.state.registry = registry
    for router in registry.routers:
        app.include_router(router)
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
    thread.start()
    end = time.monotonic() + 15
    while not server.started:
        assert time.monotonic() < end, 'API did not start'
        time.sleep(.05)
    try:
        yield 'http://127.0.0.1:%d' % listener.getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(10)


class Case(TestCase):
    def setUp(self):
        self.registry = discover()
        self.db = self.registry.database
        self.fcm = self.enterContext(Fcm())
        self.registry.push_transports['fcm'] = FcmTransport(
            self.db, self.fcm.url + '/v1/projects/synthetic/messages:send', lambda: self.fcm.expected, timeout=1)
        self.pc = self.enterContext(ClientAPI(now() + timedelta(minutes=51),
                                              json.loads((core / 'authority.json').read_text())))
        self.pc.publish(examples['H03'])
        self.url = self.enterContext(serve(self.registry))
        self.device, credential = sessions.sign_in(self.db, SCOPE.owner_id, datetime.fromisoformat(EXPIRES))
        self.phone = self.pair(credential)
        record = json.loads((folder / 'accepted.json').read_text())['Delivery']
        record.update(delivery_id='d02-' + uuid4().hex, device_session=self.device,
                      wake={'reference': str(uuid4())})
        self.record = record
        self.reference = record['wake']['reference']
        self.current = dict(authority, device_sessions=[self.device], delivery_session=self.device)
        self.registry.policies['delivery'] = self.policy

    def pair(self, credential):
        phone = Phone(self.url, credential)
        address = 'synthetic-' + uuid4().hex
        status, result = phone.call('POST', '/v1/fcm/registrations', {'registration': address})
        assert status == 200, status
        self.fcm.phones[address] = phone
        return phone

    def policy(self, tx, key):
        """Stands in for D04: the current decision comes from the PC's own record."""
        proposal = self.pc.proposals.get(self.record['proposal_id'])
        if (key != self.record['delivery_id'] or not proposal or not self.pc._open(proposal)
                or proposal['proposal_revision'] != self.record['proposal_revision']):
            raise PermissionError('decision no longer current')
        return self.record, self.current, ()

    def enqueue(self):
        with self.db.transaction(SCOPE) as tx:
            self.assertTrue(self.registry.fcm_enqueue(tx, self.record, dedup_key=self.record['delivery_id']))

    def send(self):
        return self.registry.outbox.send(SCOPE, self.record['delivery_id'])

    def reject_on_pc(self):
        body = dict(examples['H04'], response='reject_once', response_id='reject-' + uuid4().hex)
        request = Request(self.pc.url + '/v1/proposals/p42/responses', json.dumps(body).encode(), method='POST',
                          headers={'X-Device-Session': 'web-1', 'Content-Type': 'application/json'})
        with urlopen(request, timeout=10) as response:
            self.assertEqual(json.load(response)['outcome'], 'received')

    def receipts(self):
        with self.db.transaction(SCOPE) as tx:
            return sorted(event for event, in tx.connection.execute(
                'SELECT event FROM fcm_receipt WHERE reference = %s', (self.reference,)))

    def owner(self, owner=SCOPE.owner_id):
        return Scope(owner, owner, None, 'primary')

    def assertNeutral(self, message):
        # The whole FCM message: no notification part and nothing but the reference.
        self.assertEqual(set(message), {'token', 'data', 'android'})
        self.assertNotIn('notification', message['android'])
        self.assertIn(message['data'], ({'reference': self.reference}, {'withdraw': self.reference}))
        contract('WakeData', message['data'])
