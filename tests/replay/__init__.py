"""Pass only run.url to consumers. Compose stdin/stdout are evaluator-only."""
import json
import os
import subprocess
from contextlib import contextmanager
from urllib.request import Request, urlopen

from .transport import control, transport


def request(url, path, body=None, *, session=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {'Content-Type': 'application/json'}
    if session:
        headers['X-Device-Session'] = session
    with urlopen(Request(url + path, data, headers), timeout=5) as response:
        return json.load(response)


class Replay:
    def __init__(self, process, name, internal):
        self.internal = internal
        self.observer = None
        self.process = process
        if process.stdout.readline().strip() != 'ready':
            raise RuntimeError('synthetic provider unavailable')
        if internal:
            self.url = f'http://{name}:8080'
            return
        port = subprocess.check_output(['docker', 'port', name, '8080/tcp'], text=True).strip()
        if not port.startswith('127.0.0.1:'):
            raise RuntimeError('expected a loopback provider')
        self.destination = port
        self.url = 'http://' + port

    def control(self, command, **params):
        if not self.internal and (command == 'redirect' or
                                  command == 'disconnect' and params['stage'] == 'before_handler'):
            return control(self.observer, command, params)
        print(json.dumps([command, params]), file=self.process.stdin, flush=True)
        result = json.loads(self.process.stdout.readline())
        return result if self.internal else control(self.observer, command, params, result)


@contextmanager
def replay(*, witnessed=False, compose=False):
    """Use witnessed=True and route all product HTTP through run.url for full counts.

    Inside K03 cluster(), use compose=True with witnessed=True. The URL is
    on the project's internal state network. The cluster owns its teardown.
    Otherwise only receiver_counts is available: a receiver cannot observe
    a failed connection to itself. No Python helper or special headers required.
    """
    if compose and not witnessed:
        raise ValueError('internal replay requires witnessed=True')
    name = os.environ['COMPOSE_PROJECT_NAME'] + '-replay'
    cli = ['docker', 'compose']
    if not compose:
        cli.extend(['-p', name])
    service = ['replay-internal'] if compose else ['--service-ports', 'replay']
    try:
        with subprocess.Popen([*cli, 'run', '--no-deps', '--rm', '-T', '--name', name, *service], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                run = Replay(process, name, compose)
                if witnessed and not compose:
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
        if not compose:
            subprocess.run([*cli, 'down', 'replay'], check=True)
