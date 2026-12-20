"""Run a feature's Playwright module against the built standalone app, outside the checkout."""
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from tests.receiver.client_api import ClientAPI

core = Path('contracts/core')
examples = json.loads((core / 'accepted.json').read_text())
authority = json.loads((core / 'authority.json').read_text())
now = datetime.fromisoformat(os.environ['HEARTS_NOW']) + timedelta(minutes=52)


@cache
def build():
    # K00 gives both processes a private TMPDIR; share the install, never browser state.
    root = Path(tempfile.gettempdir()) / 'web-build'
    web = root / 'apps/web'
    shutil.copytree('apps/web', web, dirs_exist_ok=True, ignore=shutil.ignore_patterns('node_modules', 'dist', 'dist-synthetic'))
    shutil.copytree(core, root / core, dirs_exist_ok=True)
    if not (web / 'node_modules').exists():
        subprocess.run(['npm', 'ci', '--ignore-scripts', '--no-audit', '--no-fund'], cwd=web, check=True)
    subprocess.run(['npm', 'run', 'build', '--', '--mode', 'synthetic'], cwd=web, check=True)
    # A later ordinary build must not become the bundle served with the fixture proxy.
    subprocess.run(['npm', 'run', 'build'], cwd=web, check=True)
    shutil.copy('tests/C00/browser.mjs', web)
    return web


def browser(script: Path, api: ClientAPI):
    web = build()
    shutil.copy(script, web / 'case.mjs')
    subprocess.run(['node', 'case.mjs'], cwd=web, check=True, env={
        **os.environ, 'HEARTS_API': api.url, 'HEARTS_DEVICE_SESSION': examples['H03']['device_session'],
        'HEARTS_NOW': now.isoformat(),
    })
