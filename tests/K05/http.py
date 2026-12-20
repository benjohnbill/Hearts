"""Exercise the real control API. Only the parallel identity boundary is synthetic."""
import json
import socket
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from uvicorn import Config, Server

from server.bootstrap import application
from server.gates import Ref, prevent, require
from tests.K05.fixture import BudgetCase


@contextmanager
def serve(app):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        server = Server(Config(app, log_level='warning', access_log=False))
        thread = Thread(target=server.run, kwargs={'sockets': [listener]})
        thread.start()
        try:
            yield listener.getsockname()
        finally:
            server.should_exit = True
            thread.join()


def validate(status, body):
    folder = Path('contracts/ext/K05').resolve()
    api = json.loads((folder / 'openapi.json').read_text())
    responses = api['paths']['/v1/cost']['get']['responses']
    schema = responses[str(status)]['content']['application/json']['schema']
    registry = Registry()
    for path in (folder / 'schema.json', Path('contracts/core/schema.json').resolve()):
        record = json.loads(path.read_text())
        Draft202012Validator.check_schema(record)
        registry = registry.with_resource(path.as_uri(), Resource.from_contents(record))
    Draft202012Validator({'$id': (folder / 'openapi.json').as_uri(), **schema},
                         registry=registry, format_checker=FormatChecker()).validate(body)


class Control(BudgetCase):
    def test_only_current_grant_sees_affected_steps(self):
        app = application()
        registry = app.state.registry
        registry.policies.pop('authenticated', None)
        with self.project(), serve(app) as address:
            registry.database.dsn = self.db.dsn

            def read(expected, grant='access-v1', credential='synthetic'):
                with closing(HTTPConnection(*address, timeout=5)) as client:
                    client.request('GET', f'/v1/cost?grant_id={grant}&agent_id=career&account_id=demo-personal',
                                   headers={'Cookie': 'hearts_session=' + credential})
                    response = client.getresponse()
                    self.assertEqual(response.status, expected)
                    body = json.load(response)
                    validate(expected, body)
                    return body

            @contextmanager
            def authenticated(credentials, *, agent_id, account_id, grant_id):
                if (credentials != ('synthetic',) or grant_id not in ('access-v1', 'other')
                        or agent_id != self.scope.agent_id or account_id != self.scope.account_id):
                    raise PermissionError
                with registry.database.transaction(self.scope) as tx:
                    require(tx, Ref('session', 'web-1'), Ref('revoke', grant_id))
                    yield tx, 'web-1'

            read(403)
            registry.policies['authenticated'] = authenticated
            read(403, credential='unknown')
            self.reserve(self.call('allowed', 50))
            source = Ref('delete', 'source-v3')
            with self.db.transaction(self.scope) as tx:
                self.cost.skip(tx, self.call('blocked', 1), *self.refs, source)
            body = read(200)
            self.assertEqual(body['model']['remaining_cents'], 0)
            self.assertEqual(body['funding'], 'simulated')
            self.assertEqual([s['step_id'] for s in body['affected_steps']], ['blocked'])
            self.assertEqual(read(200, grant='other')['affected_steps'], [])
            with self.db.transaction(self.scope) as tx:
                prevent(tx, source)
            self.assertEqual(read(200)['affected_steps'], [])
            with self.db.transaction(self.scope) as tx:
                prevent(tx, self.refs[1])
            read(403)
