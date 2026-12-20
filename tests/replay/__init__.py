"""Pass only run.url to consumers. Compose stdin/stdout are evaluator-only."""
import json
import os
import subprocess
from contextlib import contextmanager
from urllib.request import Request, urlopen


def request(url, path, body=None, *, session=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {'Content-Type': 'application/json'}
    if session:
        headers['X-Device-Session'] = session
    with urlopen(Request(url + path, data, headers), timeout=5) as response:
        return json.load(response)


class Replay:
    def __init__(self, process, name):
        self.process = process
        if process.stdout.readline().strip() != 'ready':
            raise RuntimeError('synthetic provider unavailable')
        port = subprocess.check_output(['docker', 'port', name, '8080/tcp'], text=True).strip()
        if not port.startswith('127.0.0.1:'):
            raise RuntimeError('expected a loopback provider')
        self.url = 'http://' + port

    def control(self, command, **params):
        print(json.dumps([command, params]), file=self.process.stdin, flush=True)
        return json.loads(self.process.stdout.readline())


@contextmanager
def replay():
    project = os.environ['COMPOSE_PROJECT_NAME'] + '-replay'
    compose = ['docker', 'compose', '-p', project]
    try:
        with subprocess.Popen([*compose, 'run', '--no-deps', '--rm', '-T', '--name', project,
                               '--service-ports', 'replay'], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                yield Replay(process, project)
            finally:
                process.stdin.close()
                if process.wait(timeout=10):
                    raise RuntimeError('synthetic provider exited abnormally')
    finally:
        subprocess.run([*compose, 'down', 'replay'], check=True)
