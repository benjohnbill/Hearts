"""Pass only run.url to consumers. Compose stdin/stdout are evaluator-only."""
import json
import os
import subprocess
from contextlib import contextmanager
from urllib.request import Request, urlopen

from .transport import transport


def request(url, path, body=None, *, session=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {'Content-Type': 'application/json'}
    if session:
        headers['X-Device-Session'] = session
    with urlopen(Request(url + path, data, headers), timeout=5) as response:
        return json.load(response)


class Replay:
    def __init__(self, process, name):
        self.observer = None
        self.process = process
        if process.stdout.readline().strip() != 'ready':
            raise RuntimeError('synthetic provider unavailable')
        port = subprocess.check_output(['docker', 'port', name, '8080/tcp'], text=True).strip()
        if not port.startswith('127.0.0.1:'):
            raise RuntimeError('expected a loopback provider')
        self.destination = port
        self.url = 'http://' + port

    def control(self, command, **params):
        if command == 'disconnect' and params['stage'] == 'before_handler':
            if not self.observer:
                raise ValueError('first-hop injection needs a witnessed transport')
            with self.observer.lock:
                self.observer.disconnect = True
            return
        print(json.dumps([command, params]), file=self.process.stdin, flush=True)
        result = json.loads(self.process.stdout.readline())
        if command == 'reset' and self.observer:
            with self.observer.lock:
                self.observer.sent = 0
                self.observer.disconnect = False
        elif command == 'observe':
            result['receiver_counts'] = result['counts']
            coverage = 'unwitnessed'
            result['dispatches'] = None
            if self.observer:
                with self.observer.lock:
                    result['dispatches'] = self.observer.sent
                complete = self.observer.thread.is_alive() and len(result['attempts']) == result['dispatches']
                coverage = 'complete' if complete else 'gap'
            result['dispatch_coverage'] = coverage
            if coverage != 'complete':
                result['counts'] = None
        return result


@contextmanager
def replay(*, witnessed=False):
    """Use witnessed=True and route all product HTTP through run.url for full counts.

    Otherwise only receiver_counts is available: a receiver cannot observe
    a failed connection to itself. No Python helper or special headers required.
    """
    project = os.environ['COMPOSE_PROJECT_NAME'] + '-replay'
    compose = ['docker', 'compose', '-p', project]
    try:
        with subprocess.Popen([*compose, 'run', '--no-deps', '--rm', '-T', '--name', project,
                               '--service-ports', 'replay'], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                run = Replay(process, project)
                if witnessed:
                    with transport(run.destination) as observer:
                        run.observer = observer
                        run.url = f'http://127.0.0.1:{observer.server_port}'
                        yield run
                else:
                    yield run
            finally:
                process.stdin.close()
                if process.wait(timeout=10):
                    raise RuntimeError('synthetic provider exited abnormally')
    finally:
        subprocess.run([*compose, 'down', 'replay'], check=True)
