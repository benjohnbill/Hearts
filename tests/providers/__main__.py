"""Synthetic mail and calendar. Evaluator commands never travel over HTTP."""
import json
import os
import sys
from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Condition, Thread
from urllib.error import HTTPError
from urllib.request import urlopen
from urllib.parse import parse_qs, urlsplit

from tests.receiver.external_sink import ExternalSink
from tests.replay.transport import control, transport


ACCOUNT = 'demo-personal'
TARGET = 'demo-calendar/cal-42'
SIBLING = 'demo-calendar/cal-43'
START = datetime.fromisoformat(os.environ['HEARTS_NOW'])


class Sources:
    def __init__(self, sink):
        self.sink = sink
        sink.seed(ACCOUNT, TARGET, 7, {'start': '2027-01-12T14:00:00+09:00',
                                      'end': '2027-01-12T15:00:00+09:00'})
        self.pages = [[{
            'source_ref': 'mail-2', 'source_revision': 2,
            'headers': {'invite': TARGET, 'subject': '면접 일정', 'author_zone': 'Asia/Seoul'},
            'body': {'start': '2027-01-12T16:00:00+09:00'},
        }]]
        self.cursors = {}
        self.signals = []
        self.deliveries = 0
        self.reads = {'/mail': 0, '/calendar': 0}
        self.access = []
        self.failures = {}
        self.calendar = True
        self.attendees = {TARGET: []}
        self.recurrence = {TARGET: None}
        self.attendee_limit = None

        self.mail_fields = {'headers', 'body'}
        self.write = False
        self.effects = []
        self.disconnect = None
        self.pending = {}
        self.disclose = {}
        self.outcomes = {}
        self.user_edits = []
        self.hold = None
        self.waiting = False

    def control(self, command, params):
        if command == 'scope':
            if 'mail' in params:
                allowed = set(params['mail'])
                if allowed != self.mail_fields:
                    self.cursors.clear()
                    self.mail_fields = allowed
            if 'calendar' in params:
                self.calendar = params['calendar']
            if 'write' in params:
                self.write = params['write']
        elif command == 'hold':
            self.hold = params['path']
        elif command == 'waiting':
            return lock.wait_for(lambda: self.waiting, timeout=3)
        elif command == 'release':
            self.waiting = False
            lock.notify_all()
        elif command == 'attendee_limit':
            self.attendee_limit = params['limit']
        elif command == 'user_edit':
            revision, before = self.sink.state(ACCOUNT, TARGET)
            value = params.get('value', before)
            attendees = params.get('attendees', self.attendees[TARGET])
            if 'recurrence' in params:
                recurrence = params['recurrence']
                self.recurrence[TARGET] = recurrence
                if recurrence is not None:
                    # The reference series repeats weekly; preserve the sibling across later edits.
                    if SIBLING not in self.recurrence:
                        sibling = {k: (datetime.fromisoformat(v) + timedelta(weeks=1)).isoformat()
                                   for k, v in value.items()}
                        self.sink.seed(ACCOUNT, SIBLING, 1, sibling)
                        self.recurrence[SIBLING] = dict(recurrence, original_start=sibling['start'])
                        self.attendees[SIBLING] = attendees
            self.sink.seed(ACCOUNT, TARGET, revision + 1, value)
            self.user_edits.append(dict(at=self.sink.now, actor='demo-user', account_id=ACCOUNT, target=TARGET,
                                        before=before, value=value, revision=revision + 1,
                                        before_attendees=self.attendees[TARGET], attendees=attendees))
            self.attendees[TARGET] = attendees
        elif command == 'fail_read':
            self.failures[params['path']] = params['status']
        elif command == 'signal':
            self.deliveries += 1
            self.signals.append(dict(params, account_id=ACCOUNT, delivery_id=f'signal-{self.deliveries}',
                                     received_at=self.sink.now.isoformat()))
        elif command == 'pages':
            self.pages = params['pages']
        elif command == 'advance':
            self.sink.now += timedelta(seconds=params['seconds'])
        elif command == 'disconnect':
            self.disconnect = params['stage']
        elif command == 'resolve':
            attempt = params['attempt_id']
            body = self.pending.pop(attempt, None)
            if body is None:
                return 'not_pending'
            if params['apply']:
                self.deliver(body)
            else:
                self.outcomes[attempt] = 'not_applied'
        elif command == 'reveal':
            key = (params['attempt_id'] if 'attempt_id' in params
                   else (params['target'], str(params['revision'])))
            self.disclose[key] = params['findings']
        elif command == 'gap':
            self.sink.mark_gap()
        elif command == 'observe':
            return dict(counts=self.sink.counts(), attempts=list(map(asdict, self.sink.attempts)),
                        arrivals=list(map(asdict, self.sink.arrivals)), effects=self.effects,
                        user_edits=self.user_edits, reads=self.access)
        else:
            raise ValueError('unknown command')

    def post(self, path, body):
        try:
            result = urlopen(self.sink.url + path, json.dumps(body).encode(), timeout=2)
        except HTTPError as exc:
            result = exc
        with result:
            return result.status, json.load(result)

    def dispatch(self, body):
        status, result = self.post('/attempts', body)
        if status != 200:
            return status, result
        if not self.write:
            return 403, {'code': 'not_permitted'}
        interruption, self.disconnect = self.disconnect, None
        if interruption == 'before_arrival':
            self.pending[body['attempt_id']] = body
            return None
        response = self.deliver(body)
        return None if interruption == 'after_effect' else response

    def deliver(self, body):
        target = body['target']
        before = self.sink.state(ACCOUNT, target)[1] if target in self.recurrence else None
        status, result = self.post('/changes', body)
        self.outcomes[body['attempt_id']] = 'applied' if status == 200 else 'not_applied'
        if status == 200:
            self.effects.append(dict(asdict(self.sink.effects[-1]), actor='career',
                                     before=before, revision=result['revision']))
        return status, result

    def proof(self, query):
        if 'attempt_id' not in query:
            key = query.get('target', [''])[0], query.get('revision', [''])[0]
            if 'actor' in self.disclose.get(key, ()):
                for record in self.user_edits:
                    if (record['target'], str(record['revision'])) == key:
                        return {'actor': record['actor']}
            return {}
        attempt = query['attempt_id'][0]
        if attempt not in self.outcomes:
            return {}
        findings = {}
        matching = [row for row in self.sink.attempts if row.attempt_id == attempt]
        identities = {(row.account_id, row.target) for row in matching}
        if len(identities) != 1:
            return {}
        account, target = identities.pop()
        if account != ACCOUNT or target not in self.recurrence:
            return {}
        if len(matching) == 1:
            findings['outcome'] = self.outcomes[attempt]
            if findings['outcome'] == 'applied':
                findings['actor'] = next(e['actor'] for e in self.effects if e['attempt_id'] == attempt)
        if self.sink.counts() is not None:
            findings['effect_count'] = sum(
                row['account_id'] == account and row['target'] == target
                for history in (self.effects, self.user_edits) for row in history)
        return {k: v for k, v in findings.items() if k in self.disclose.get(attempt, ())}

    def delay(self, path):
        if self.hold == path:
            self.hold = None
            self.waiting = True
            lock.notify_all()
            lock.wait_for(lambda: not self.waiting)

    def read(self, path, query):
        now = self.sink.now.isoformat()
        if path == '/context':
            return 200, dict(now=now, user='demo-user', time_zone='Asia/Seoul', account_id=ACCOUNT,
                             meeting_until='2027-01-11T11:00:00+09:00',
                             scope='calendar.write' if self.write else 'synthetic_read_and_propose_only')
        if path == '/signals':
            signals, self.signals = self.signals, []
            return 200, [s for s in signals if (self.calendar if s['source_ref'] == TARGET else self.mail_fields)]
        if path not in self.reads and path != '/proof':
            return 404, {'code': 'not_found'}
        account = query.get('account_id', [ACCOUNT])[0]
        if path == '/mail':
            fields = query.get('fields', ['headers'])[0].split(',')
            allowed = set(fields) <= self.mail_fields
        else:
            fields = ['proof'] if path == '/proof' else [
                'start', 'end', 'time_zone', 'attendees', 'attendees_complete', 'recurrence']
            allowed = self.calendar
        if not allowed or account != ACCOUNT:
            response = 403, {'code': 'not_permitted'}
        elif path in self.failures:
            response = self.failures.pop(path), {'code': 'unavailable'}
        elif path == '/proof':
            response = 200, self.proof(query)
        else:
            response = self.source(path, query, fields, now)
        self.access.append(dict(path=path, status=response[0], account_id=account,
                                fields=fields, at=now))
        return response

    def source(self, path, query, fields, now):
        if path == '/mail' and 'cursor' in query:
            cursor = query['cursor'][0], frozenset(fields)
            if cursor not in self.cursors:
                return 404, {'code': 'expired_cursor'}
            read_id, pages, index = self.cursors[cursor]
        else:
            read_id = ('m' if path == '/mail' else 'e') + str(self.reads[path])
            self.reads[path] += 1
            pages, index = self.pages, 0
        result = dict(account_id=ACCOUNT, read_id=read_id, observed_at=now)
        if path == '/mail':
            include = set(fields) | {'source_ref', 'source_revision'}
            items = [{k: v for k, v in item.items() if k in include} for item in pages[index]]
            next_page = None
            if index + 1 < len(pages):
                next_page = f'{read_id}-{index + 1}'
                self.cursors[next_page, frozenset(fields)] = (read_id, pages, index + 1)
            return 200, dict(result, items=items, next=next_page,
                             coverage='partial' if next_page else 'complete')
        target = query.get('target', [TARGET])[0]
        if target not in self.recurrence:
            return 404, {'code': 'not_found'}
        revision, values = self.sink.state(ACCOUNT, target)
        attendees = self.attendees[target]
        visible = attendees if self.attendee_limit is None else attendees[:self.attendee_limit]
        return 200, dict(result, source_ref=target, source_revision=revision, time_zone='Asia/Seoul',
                         values=values, attendees=visible, attendees_complete=len(visible) == len(attendees),
                         recurrence=self.recurrence[target])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        route = urlsplit(self.path)
        with lock:
            response = sources.read(route.path, parse_qs(route.query))
            sources.delay(route.path)
        self.reply(*response)

    def do_POST(self):
        if self.path != '/changes':
            return self.reply(404, {'code': 'not_found'})
        self.connection.settimeout(2)
        try:
            length = int(self.headers.get('Content-Length', '0'))
            body = json.loads(self.rfile.read(length)) if 0 < length <= 65536 else None
        except (ValueError, TimeoutError):
            body = None
        with lock:
            response = sources.dispatch(body)
            sources.delay(self.path)
        if response is not None:
            self.reply(*response)

    def reply(self, status, result):
        data = json.dumps(result).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            # A crashed client can no longer receive an already committed result.
            self.close_connection = True


lock = Condition()
internal = os.environ.get('HEARTS_WITNESS') == '1'
bind = ('127.0.0.1', 0) if internal else ('', 8080)
with ExitStack() as receivers, ThreadingHTTPServer(bind, Handler) as server, ExitStack() as routes:
    sources = Sources(receivers.enter_context(ExternalSink(START)))
    Thread(target=server.serve_forever, daemon=True).start()
    if internal:
        witness = routes.enter_context(transport(f'127.0.0.1:{server.server_port}', ('', 8080)))
    print('ready')
    for line in sys.stdin:
        command, params = json.loads(line)
        with lock:
            if command == 'reset':
                sources.control('release', {})
                receivers.close()
                sources = Sources(receivers.enter_context(ExternalSink(START)))
                result = None
            elif internal and (command == 'redirect' or
                               command == 'disconnect' and params['stage'] == 'before_handler'):
                result = None
            else:
                result = sources.control(command, params)
            if internal:
                result = control(witness, command, params, result)
            print(json.dumps(result, default=datetime.isoformat))
    server.shutdown()
