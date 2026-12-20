"""Compose fixture for make case. Every invocation gets a new database and network."""
import os
import secrets
import subprocess
from contextlib import contextmanager
from pathlib import Path


def compose(*args, check=True, **options):
    return subprocess.run(['docker', 'compose', *args], check=check, **options)


@contextmanager
def cluster():
    fixture = Path(os.environ['HEARTS_FIXTURE'])
    os.environ['COMPOSE_PROJECT_NAME'] += '-' + fixture.name.lower()
    deps = Path(os.environ['TMPDIR']) / 'server-deps'
    if not deps.exists():
        subprocess.run(['uv', 'pip', 'install', '--no-config', '--quiet', '--only-binary=:all:',
                        '--python-version=3.13', '--target', deps, '-r', 'server/pyproject.toml'], check=True)
    os.environ['HEARTS_PACKAGES'] = str(deps)
    os.environ['POSTGRES_PASSWORD'] = secrets.token_hex(32)
    try:
        compose('up', '--detach', '--wait', '--wait-timeout', '30', 'postgres')
        compose('run', '--rm', '-T', 'migrate')
        yield
    finally:
        compose('down', '--volumes', '--timeout', '1')
