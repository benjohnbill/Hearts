"""PostgreSQL transactions for already authorized server operations."""
import logging
import os
import tomllib
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from contracts import core, handoffs

VERSION = tomllib.loads(Path(__file__).parents[1].joinpath('pyproject.toml').read_text())['project']['version']
TERMINAL = ['succeeded', 'stopped', 'failed', 'not_applied']


def now():
    fixed = os.environ.get('HEARTS_NOW')
    return datetime.fromisoformat(fixed) if fixed else datetime.now(UTC)


class Scope(NamedTuple):
    requester_id: str
    owner_id: str
    account_id: str | None
    agent_id: str


class TraceSink(NamedTuple):
    """The adapter makes one time-bounded attempt, raising on transport failure."""
    envelope: Callable[[Scope], dict]
    receive: Callable[[bytes], None]


def set_scope(connection, scope):
    # set_config(..., true) is parameterized SET LOCAL. Empty account denotes not applicable.
    for key, value in scope._asdict().items():
        if key == 'account_id' and value is None:
            value = ''
        elif not value or not value.strip():
            raise PermissionError('unresolved scope')
        connection.execute('SELECT set_config(%s, %s, true)', ('hearts.' + key, value))


class StaleAssignment(Exception):
    """The worker no longer owns this step revision."""


class Database:
    def __init__(self, dsn=''):
        self.dsn = dsn
        self.set_scope = set_scope
        self.trace_sink: TraceSink | None = None

    @contextmanager
    def transaction(self, scope: Scope):
        sink = self.trace_sink
        with psycopg.connect(self.dsn) as connection, connection.transaction():
            self.set_scope(connection, scope)
            tx = Transaction(connection, scope, [] if sink else None)
            yield tx
            # Nested savepoints can roll back while the outer transaction still commits.
            if not tx._inserted:
                return
            traces = list(tx._saved_traces())
        # A receiver never runs under a row lock or before commit.
        if not traces:
            return
        acknowledged = []
        try:
            envelope = sink.envelope(scope)
            tx._check(envelope)
            for trace in traces:
                sink.receive(handoffs.encode('H10', dict(envelope, handoff='H10', **trace)))
                acknowledged.append(trace['trace_id'])
        except (OSError, HTTPException):
            # No retry here: the rest of this batch stays pending, not the business work.
            logging.warning('H10 delivery gap')
        if acknowledged:
            try:
                with self.transaction(scope) as receipt:
                    receipt.connection.execute('''
                        UPDATE step_state SET trace_pending = false
                        WHERE trace_pending AND trace->>'trace_id' = ANY(%s)
                    ''', (acknowledged,))
            except psycopg.OperationalError:
                logging.warning('H10 acknowledgement gap')

    def claim(self, scope: Scope, *, handler, worker_id, lease):
        """Return only after committing the short claim. A wake is not permission to send."""
        with self.transaction(scope) as tx:
            instant = now()
            expires = instant + lease
            if expires <= instant or not worker_id:
                raise ValueError('invalid assignment')
            row = tx.connection.execute('''
                SELECT progress FROM step_state WHERE handler = %s AND wake_at <= %s
                  AND progress->>'state' <> ALL(%s)
                ORDER BY wake_at, task_id, step_id FOR UPDATE SKIP LOCKED LIMIT 1
            ''', (handler, instant, TERMINAL)).fetchone()
            if not row:
                return None
            step, = row
            tx._retire(step)
            step['assignment_revision'] += 1
            step['state_revision'] += 1
            step['next_check'] = expires.isoformat()
            tx._append(step, handler, worker_id)
            return step


class Transaction:
    def __init__(self, connection, scope, inserted):
        self.connection = connection
        self.scope = scope
        self._inserted = inserted

    def _saved_traces(self):
        for key in self._inserted:
            row = self.connection.execute('''
                SELECT trace FROM step_state WHERE task_id = %s AND step_id = %s
                  AND state_revision = %s AND trace->>'trace_id' = %s
            ''', key).fetchone()
            if row:
                yield row[0]

    def _check(self, envelope):
        if any(envelope[key] != getattr(self.scope, key) for key in ('requester_id', 'owner_id', 'agent_id')):
            raise PermissionError('wrong scope')

    def _step(self, progress):
        core.validate('H07', progress)
        self._check(progress)
        # Store only progress, never the device session or a stale authorization envelope.
        fields = ('task_id', 'step_id', 'operation_key', 'attempt_id', 'state_revision', 'assignment_revision',
                  'state', 'checkpoint', 'control_holder', 'wait_reason', 'next_check')
        step = {key: progress[key] for key in fields if key in progress}
        if step['state'] in TERMINAL:
            step['next_check'] = None
        return step

    def schedule(self, progress: dict, *, handler: str):
        step = self._step(progress)
        if step['state_revision'] != 1:
            raise ValueError('not the first revision')
        self._append(step, handler)

    def _retire(self, step):
        self.connection.execute('''
            UPDATE step_state SET wake_at = NULL
            WHERE task_id = %s AND step_id = %s AND state_revision = %s
        ''', (step['task_id'], step['step_id'], step['state_revision']))

    def advance(self, progress, *, worker_id):
        step = self._step(progress)
        row = self.connection.execute('''
            SELECT progress, handler, wake_at FROM step_state
            WHERE task_id = %s AND step_id = %s AND worker_id = %s AND wake_at IS NOT NULL
            FOR UPDATE
        ''', (step['task_id'], step['step_id'], worker_id)).fetchone()
        if not row or row[2] <= now():
            raise StaleAssignment
        previous, handler, _ = row
        if (previous['state_revision'] + 1 != step['state_revision']
                or previous['assignment_revision'] != step['assignment_revision']
                or previous['operation_key'] != step['operation_key']):
            raise StaleAssignment
        self._retire(previous)
        self._append(step, handler)

    def _append(self, step, handler, worker_id=None):
        # A local transition is not a provider attempt or evidence of a provider result.
        stamp = now().isoformat()
        trace = dict(trace_id=str(uuid4()), stage='execution', attempt_id=str(uuid4()),
                     software_version=VERSION, started_at=stamp, ended_at=stamp,
                     outcome_class='success', cost=None, unit='KRW')
        inserted = self.connection.execute('''
            INSERT INTO step_state (task_id, step_id, state_revision, progress, handler, worker_id,
                                    wake_at, trace, trace_pending)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
        ''', (step['task_id'], step['step_id'], step['state_revision'], Jsonb(step),
              handler, worker_id, step['next_check'], Jsonb(trace), self._inserted is not None))
        if inserted.rowcount:
            if self._inserted is not None:
                self._inserted.append((step['task_id'], step['step_id'], step['state_revision'], trace['trace_id']))
        else:
            saved = self.connection.execute('''
                SELECT progress, handler FROM step_state WHERE task_id = %s AND step_id = %s AND state_revision = 1
            ''', (step['task_id'], step['step_id'])).fetchone()
            if saved != (step, handler):
                raise ValueError('conflicting step revision')

    def traces(self, envelope, *, pending_only=False):
        self._check(envelope)
        query = 'SELECT trace FROM step_state'
        if pending_only:
            query += ' WHERE trace_pending'
        for trace, in self.connection.execute(query):
            record = dict(envelope, handoff='H10', **trace)
            handoffs.validate('H10', record)
            yield record

    def progress(self, task_id, step_id, envelope, *, history=False):
        """Re-envelope only authorized progress, never an old session's credentials."""
        self._check(envelope)
        if history:
            records = self.history(task_id, step_id)
        else:
            rows = self.connection.execute('''
                SELECT progress FROM step_state WHERE task_id = %s AND step_id = %s
                ORDER BY state_revision DESC LIMIT 1
            ''', (task_id, step_id))
            records = [row[0] for row in rows]
        for record in records:
            record.update(envelope, handoff='H07')
            core.validate('H07', record)
        return records

    def history(self, task_id, step_id):
        rows = self.connection.execute('''
            SELECT progress FROM step_state WHERE task_id = %s AND step_id = %s ORDER BY state_revision
        ''', (task_id, step_id))
        return [row[0] for row in rows]
