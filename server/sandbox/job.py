"""Only trusted workers receive the per-run local execution channel."""
import re
import socket
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType
from typing import NamedTuple

from server.bootstrap import Registry
from server.gates import require, require_active
from server.sandbox.page import Page
from server.sandbox.wire import exchange
from server.state import Scope, now


class Use(NamedTuple):
    """A policy must resolve current authority for this exact program or site revision."""
    destination: str
    digest: str


@dataclass(frozen=True)
class Job:
    registry: Registry
    scope: Scope
    step: Mapping
    worker_id: str

    def __post_init__(self):
        # K03 callers may subsequently advance or reuse their mutable progress record.
        object.__setattr__(self, 'step', MappingProxyType(dict(self.step)))

    def _check(self, operation: Use):
        policy = self.registry.policies.get('sandbox')
        if policy is None:
            raise PermissionError('missing sandbox policy')
        with self.registry.database.transaction(self.scope) as tx:
            require(tx)
            row = tx.connection.execute('''
                SELECT progress, wake_at FROM step_state
                WHERE task_id = %s AND step_id = %s AND worker_id = %s AND wake_at > %s
                FOR SHARE
            ''', (self.step['task_id'], self.step['step_id'], self.worker_id, now())).fetchone()
            if not row or row[0] != self.step:
                raise PermissionError('inactive sandbox assignment')
            refs = policy(tx, row[0], operation)
            if not refs:
                raise PermissionError('unresolved sandbox authority')
            require_active(tx, self.step['task_id'], self.step['operation_key'], *refs)
            if row[1] <= now():
                raise PermissionError('expired sandbox assignment')

    @contextmanager
    def _connect(self, operation):
        self._check(operation)
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(30)
            sock.connect('/run/hearts/execute')
            with sock.makefile('rwb') as channel:
                yield channel

    def run(self, source: str) -> tuple[int, str]:
        use = Use('python', sha256(source.encode()).hexdigest())
        with self._connect(use) as channel:
            result = exchange(channel, {'python': source}, lambda: self._check(use))
            self._check(use)
            return result['exit'], result['output']

    @contextmanager
    def browser(self, origin: str, html: str):
        """Render only a caller-authorized, supplied .test document. No live adapter."""
        if not re.fullmatch(r'https://[a-z0-9-]+\.test', origin):
            raise PermissionError('unverified browser route')
        use = Use(origin, sha256(html.encode()).hexdigest())
        with self._connect(use) as channel:
            page = Page(self, use, channel)
            page._request(page, 'open', origin=origin, html=html)
            try:
                yield page
            finally:
                page._close()
