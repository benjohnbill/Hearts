"""An actual offline Compose process receives the controlled clock, not host secrets."""
import os
import socket
import subprocess
from pathlib import Path

fixture = Path(os.environ['HEARTS_FIXTURE'])
assert not list(fixture.iterdir())
(fixture / 'positive-only').touch()
result = subprocess.run(
    ['docker', 'compose', 'run', '--rm', '--no-deps', '-T', 'offline'],
    check=True, capture_output=True, text=True,
)
assert result.stdout.strip() == '2027-01-11T10:10:00+09:00'

with socket.socket() as first, socket.socket() as second:
    for listener in (first, second):
        listener.bind((os.environ['HEARTS_HOST'], int(os.environ['HEARTS_PORT'])))
        listener.listen()
        assert listener.getsockname()[0] == '127.0.0.1'
    assert first.getsockname() != second.getsockname()
assert os.environ['COMPOSE_PROJECT_NAME']
assert os.environ['COMPOSE_FILE'].split(os.pathsep)[0] == str(Path('compose.yaml').resolve())
