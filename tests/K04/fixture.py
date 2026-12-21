"""Isolated Google boundary, real Google verifier and registered ASGI application."""
import json
import secrets
import socket
import threading
import time
from contextlib import closing, contextmanager
from datetime import UTC
from http.client import HTTPConnection, HTTPResponse
from http.server import BaseHTTPRequestHandler
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from pathlib import Path
from functools import cache, partial
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from google.auth import _helpers, crypt, jwt
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from server.bootstrap import application
from server.state import now

ORIGIN = 'https://client.invalid'
AUDIENCE = 'hearts.apps.googleusercontent.com'
REDIRECT = ORIGIN + '/return'


def run(*cases):
    import unittest
    suite = unittest.TestSuite(unittest.FunctionTestCase(case) for case in cases)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)


@cache
def contract():
    folder = Path('contracts/ext/K04').resolve()
    spec = json.loads((folder / 'openapi.json').read_text())
    assert spec['openapi'].startswith('3.1.')
    registry = Registry()
    for path in (folder / 'schema.json', Path('contracts/core/schema.json').resolve()):
        doc = json.loads(path.read_text())
        Draft202012Validator.check_schema(doc)
        registry = registry.with_resource(path.as_uri(), Resource.from_contents(doc))
    return spec['paths'], registry, (folder / 'openapi.json').as_uri()


def validate(path, data, status, response):
    if not path.startswith('/v1/access/'):
        return
    paths, registry, uri = contract()
    op = paths[path]['get' if data is None else 'post']

    def check(ref, value):
        schema = {'$id': uri, **ref['content']['application/json']['schema']}
        assert Draft202012Validator(schema, registry=registry, format_checker=FormatChecker()).is_valid(value), path

    if status == 200 and data is not None:
        check(op['requestBody'], data)
    check(op['responses'][str(status)], response)


class Provider:
    def __init__(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.signer = crypt.RSASigner(key, 'isolated')
        self.public = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
        self.codes = {}
        self.outage = False
        self.scopes = None
        self.issued = {}
        self.arrivals = []
        self.outcome = 'succeeded'
        self.before_start = self.at_start = self.after_arrival = None
        self.response_timeout = 10
        self.reply = None

    def code(self, url, subject, **claims):
        args = parse_qs(urlsplit(url).query)
        assert args['client_id'] == [AUDIENCE] and args['redirect_uri'] == [REDIRECT]
        assert args['code_challenge_method'] == ['S256']
        instant = int(now().timestamp())
        payload = dict(sub=subject, iat=instant, exp=instant + 3600,
                       iss='https://accounts.google.com', aud=AUDIENCE, nonce=args['nonce'][0])
        payload.update(claims)
        value = secrets.token_urlsafe()
        self.codes[value] = (args, payload)
        return {'state': args['state'][0], 'code': value}

    def __call__(self, url, method='GET', body=None, **kwargs):
        if url == 'https://www.googleapis.com/oauth2/v1/certs' and method == 'GET':
            if self.outage:
                return SimpleNamespace(status=503, data=b'')
            response = {'isolated': self.public}
        else:
            assert url == 'https://oauth2.googleapis.com/token' and method == 'POST'
            form = parse_qs(body.decode())
            args, claims = self.codes.pop(form['code'][0])
            assert form['client_id'] == [AUDIENCE] and form['redirect_uri'] == [REDIRECT]
            from base64 import urlsafe_b64encode
            from hashlib import sha256
            challenge = urlsafe_b64encode(sha256(form['code_verifier'][0].encode()).digest()).rstrip(b'=')
            assert args['code_challenge'] == [challenge.decode()]
            response = dict(scope=args['scope'][0] if self.scopes is None else self.scopes, expires_in=3600)
            response['id_token'] = jwt.encode(self.signer, claims).decode()
            response['access_token'] = secrets.token_urlsafe()
            self.issued[response['access_token']] = claims['sub']
        return SimpleNamespace(status=200, data=json.dumps(response).encode())


    @contextmanager
    def transport(self, *, operation, account_id, agent_id):
        from server.access.transport import AccountTransport
        provider = self

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                assert self.path == '/' + operation
                subject = provider.issued[self.headers['Authorization'].removeprefix('Bearer ')]
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                provider.arrivals.append((subject, payload['source'], tuple(payload['fields'])))
                if provider.after_arrival:
                    provider.after_arrival()
                if provider.reply:
                    provider.reply(self.connection)
                    return
                if provider.outcome == 'pending':
                    return  # Lost response.
                self.send_response_only(200 if provider.outcome == 'succeeded' else 503)
                self.end_headers()
                self.wfile.write(json.dumps({'marker': subject}).encode())

        with ThreadPoolExecutor(1) as receiver:
            with socket.create_connection(self.listener.getsockname(), timeout=5) as stream:
                stream.setblocking(False)

                def observe():
                    peer, address = self.listener.accept()
                    with peer:
                        peer.settimeout(5)
                        Receiver(peer, address, None)

                def encode(credential, source, fields):
                    if self.at_start:
                        self.at_start()
                    body = json.dumps(dict(source=source, fields=fields)).encode()
                    return (f'POST /{operation} HTTP/1.0\r\nAuthorization: Bearer {credential}\r\n'
                            f'Content-Length: {len(body)}\r\n\r\n').encode() + body

                def receive(reader):
                    with HTTPResponse(SimpleNamespace(makefile=lambda mode: reader)) as response:
                        response.begin()
                        if response.status == 200:
                            return 'succeeded', json.loads(response.read())
                        return 'failed', None

                future = receiver.submit(observe)
                if self.before_start:
                    self.before_start()
                yield AccountTransport(stream, encode, receive, self.response_timeout)
            future.result(5)


class Client:
    def __init__(self, port, provider):
        self.port = port
        self.provider = provider
        self.cookies = SimpleCookie()

    def call(self, path, data=None, *, expected=200, headers=None, origin=ORIGIN):
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as http:
            http.putrequest('GET' if data is None else 'POST', path)
            if origin:
                http.putheader('Origin', origin)
            if headers is None:
                headers = [('Cookie', f'{k}={v.value}') for k, v in self.cookies.items()]
            for key, value in headers:
                http.putheader(key, value)
            body = None if data is None else json.dumps(data).encode()
            if body is not None:
                http.putheader('Content-Type', 'application/json')
                http.putheader('Content-Length', str(len(body)))
            http.endheaders(body)
            response = http.getresponse()
            assert response.status == expected, (path, response.status, expected)
            for value in response.headers.get_all('set-cookie', []):
                assert 'HttpOnly' in value and 'Secure' in value and 'SameSite=strict' in value
                self.cookies.load(value)
            result = json.loads(response.read())
            validate(path, data, expected, result)
            return result

    def start(self, **params):
        return self.call('/v1/access/start', params or {'operation': 'sign_in'})['url']

    def login(self, subject='owner'):
        code = self.provider.code(self.start(), subject)
        self.identity = self.call('/v1/access/complete', code)
        return self.identity

    def connect(self, subject='personal', agent='career', purpose='compare'):
        url = self.start(operation='connect', agent_id=agent, purpose=purpose,
                         mail_source='mail-2', calendar_source='cal-42')
        scopes = parse_qs(urlsplit(url).query)['scope'][0].split()
        assert set(scopes) == {'openid', 'https://www.googleapis.com/auth/gmail.metadata',
                               'https://www.googleapis.com/auth/calendar.events.readonly'}
        return self.call('/v1/access/complete', self.provider.code(url, subject))

    def extend(self, grant, operation, subject='personal', expected=200):
        start = self.start(operation=operation, account_id=grant['account_id'],
                           agent_id=grant['agent_id'], grant_id=grant['grant_id'])
        return self.call('/v1/access/complete', self.provider.code(start, subject), expected=expected)

    def aws(self, grant, fields, **kwargs):
        return self.call('/v1/access/grants', dict(route(grant), operation='aws', recipient='hearts',
                         purpose=grant['grant']['purpose'], fields=fields, channel='internal',
                         valid_until='2027-01-11T10:30:00+09:00', **kwargs))

    def revoke(self, grant, expected=200):
        return self.call('/v1/access/revoke', route(grant), expected=expected)

    @property
    def credential(self):
        return self.cookies['hearts_session'].value


def route(grant):
    return {key: grant[key] for key in ('account_id', 'agent_id', 'grant_id')}


def schedule(registry, client, grant, task):
    from contracts import core
    with registry.policies['authenticated']((client.credential,), **route(grant)) as (tx, device):
        envelope = dict(contract_version='1.2.0', required_extensions=[], requester_id=tx.scope.owner_id,
                        owner_id=tx.scope.owner_id, roles=['owner'], agent_id=tx.scope.agent_id,
                        device_session=device, grant=grant['grant'])
        record = dict(envelope, handoff='H07', task_id=task, step_id='read', operation_key=task,
                      state_revision=1, assignment_revision=1, state='waiting', checkpoint='held',
                      control_holder='owner', wait_reason='due', next_check=None)
        core.validate('H07', record)
        tx.schedule(record, handler='read')
        registry.policies['bind_progress'](tx, task, 'read', grant['grant_id'])
        trace, = tx.traces(envelope, limit=1)
        assert client.credential not in json.dumps(trace)
    return f'/v1/tasks/{task}/steps/read'


@contextmanager
def fixture(dsn=''):
    _helpers.utcnow = lambda: now().astimezone(UTC).replace(tzinfo=None)
    app = application()
    provider = Provider()
    registry = app.state.registry
    registry.database.dsn = dsn
    registry.google.client_id = AUDIENCE
    from cryptography.fernet import Fernet
    registry.google.vault = Fernet(Fernet.generate_key())
    registry.google.redirect = REDIRECT
    registry.google.client_credential = secrets.token_urlsafe()
    registry.google.request = provider
    with socket.socket() as sock, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        provider.listener = listener
        connector = partial(provider.transport)
        connector.endpoints = dict.fromkeys(('headers', 'calendar', 'body'), listener.getsockname())
        registry.policies['account_transport'] = connector
        sock.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level='warning'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline
            time.sleep(.01)
        try:
            yield registry, Client(sock.getsockname()[1], provider)
        finally:
            server.should_exit = True
            thread.join(5)
            assert not thread.is_alive()
