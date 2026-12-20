"""Pass only run.url to consumers. Compose stdin/stdout are evaluator-only."""
import json
import os
import subprocess
from collections import Counter
from contextlib import contextmanager
from urllib.request import Request, urlopen

from tests.receiver import Loopback, error


class DispatchObserver(Loopback):
    """Write-only first-hop witness for synthetic callers, including child processes."""

    def __init__(self):
        self.sent = Counter()

    def receive(self, method, path, session, body):
        if method != 'POST' or path != '/dispatch':
            return error(404, 'not_found')
        if not body or not isinstance(body.get('attempt_id'), str):
            return error(422, 'invalid_contract')
        self.sent[body['attempt_id']] += 1
        return 200, {'outcome': 'received'}


def request(url, path, body=None, *, session=None):
    data = json.dumps(body).encode() if body is not None else None
    if path == '/changes' and data and 'HEARTS_DISPATCH' in os.environ:
        request(os.environ['HEARTS_DISPATCH'], '/dispatch', {'attempt_id': body.get('attempt_id')})
    headers = {'Content-Type': 'application/json'}
    if session:
        headers['X-Device-Session'] = session
    with urlopen(Request(url + path, data, headers), timeout=5) as response:
        return json.load(response)


class Replay:
    def __init__(self, process, name, observer):
        self.observer = observer
        self.process = process
        if process.stdout.readline().strip() != 'ready':
            raise RuntimeError('synthetic provider unavailable')
        port = subprocess.check_output(['docker', 'port', name, '8080/tcp'], text=True).strip()
        if not port.startswith('127.0.0.1:'):
            raise RuntimeError('expected a loopback provider')
        self.url = 'http://' + port

    def control(self, command, **params):
        print(json.dumps([command, params]), file=self.process.stdin, flush=True)
        result = json.loads(self.process.stdout.readline())
        if command == 'reset':
            self.observer.sent.clear()
        elif command == 'observe':
            seen = Counter(row['attempt_id'] for row in result['attempts'])
            if seen != self.observer.sent or not self.observer.thread.is_alive():
                result['counts'] = None
        return result


@contextmanager
def replay():
    project = os.environ['COMPOSE_PROJECT_NAME'] + '-replay'
    compose = ['docker', 'compose', '-p', project]
    try:
        with subprocess.Popen([*compose, 'run', '--no-deps', '--rm', '-T', '--name', project,
                               '--service-ports', 'replay'], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                with DispatchObserver() as observer:
                    os.environ['HEARTS_DISPATCH'] = observer.url
                    try:
                        yield Replay(process, project, observer)
                    finally:
                        del os.environ['HEARTS_DISPATCH']
            finally:
                process.stdin.close()
                if process.wait(timeout=10):
                    raise RuntimeError('synthetic provider exited abnormally')
    finally:
        subprocess.run([*compose, 'down', 'replay'], check=True)
