from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase


def missing_owner():
    from server.migrations.index import plan

    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / 'A01').mkdir()
        (root / 'A01/manifest').write_text('{"depends_on":["Z01"],"files":["child.sql"]}')
        with TestCase().assertRaisesRegex(ValueError, 'Z01'):
            plan(root)


def loss_and_isolation():
    import os
    import subprocess
    import sys
    from datetime import timedelta

    from server.state import StaleAssignment
    from tests.K03.examples import DATABASE, NOW, SCOPE, STEP, advance, claim, envelope, schedule

    # Abrupt process exit: no Python cleanup or transaction context exit.
    crash = subprocess.run([sys.executable, '-c', '''
import os
from tests.K03.examples import DATABASE, SCOPE, schedule
with DATABASE.transaction(SCOPE) as tx:
    schedule(tx)
    os._exit(72)
'''])
    assert crash.returncode == 72
    with DATABASE.transaction(SCOPE) as tx:
        assert not tx.history(*STEP) and not list(tx.traces(envelope('aggregate')))
    assert claim('after-loss') is None

    with DATABASE.transaction(SCOPE) as tx:
        schedule(tx)
        assert tx.connection.execute('''
            SELECT NOT rolsuper AND NOT rolbypassrls AND oid <> (
              SELECT relowner FROM pg_class WHERE oid = 'step_state'::regclass
            ) FROM pg_roles WHERE rolname = current_user
        ''').fetchone() == (True,)
    for other in [SCOPE._replace(account_id='separate'), SCOPE._replace(agent_id='other'),
                  SCOPE._replace(owner_id='second'), SCOPE._replace(requester_id='stranger'),
                  SCOPE._replace(account_id=None)]:
        with DATABASE.transaction(other) as tx:
            assert not tx.history(*STEP)
        assert DATABASE.claim(other, handler='recheck', worker_id='blocked', lease=timedelta(minutes=1)) is None

    first = claim('lost')
    assert first['state_revision'] == 2 and first['assignment_revision'] == 2
    assert claim('another') is None
    os.environ['HEARTS_NOW'] = (NOW + timedelta(minutes=1)).isoformat()
    with TestCase().assertRaises(StaleAssignment), DATABASE.transaction(SCOPE) as tx:
        advance(tx, dict(first, state_revision=3), 'lost')
    replacement = claim('active')
    assert replacement['assignment_revision'] == 3 and replacement['state_revision'] == 3
    for worker, stale in [('lost', replacement), ('active', first)]:
        with TestCase().assertRaises(StaleAssignment), DATABASE.transaction(SCOPE) as tx:
            advance(tx, dict(stale, state_revision=4), worker)
    with DATABASE.transaction(SCOPE) as tx:
        assert tx.history(*STEP)[-1] == replacement
        with TestCase().assertRaises(PermissionError):
            list(tx.traces(dict(envelope('aggregate'), owner_id='other')))
    with DATABASE.transaction(SCOPE) as tx:
        tx.connection.execute("SET LOCAL lock_timeout = '500ms'")
        advance(tx, dict(replacement, state_revision=4, state='pending', checkpoint='read-issued',
                         wait_reason='confirmation', next_check=None), 'active')
    with DATABASE.transaction(SCOPE) as tx:
        schedule(tx)
        assert [step['checkpoint'] for step in tx.history(*STEP)] == [
            'before-check', 'before-check', 'before-check', 'read-issued']
    assert claim('another') is None


def terminal_restart():
    import os
    from datetime import timedelta

    from server.state import Database
    from tests.K03.examples import DATABASE, NOW, SCOPE, advance, claim, schedule

    for state in ('succeeded', 'stopped', 'failed', 'not_applied'):
        os.environ['HEARTS_NOW'] = NOW.isoformat()
        with DATABASE.transaction(SCOPE) as tx:
            schedule(tx, 'terminal-' + state)
        assigned = claim('first')
        with DATABASE.transaction(SCOPE) as tx:
            advance(tx, dict(assigned, state_revision=3, state=state, wait_reason=None), 'first')
        os.environ['HEARTS_NOW'] = (NOW + timedelta(minutes=2)).isoformat()
        assert claim('replacement', Database()) is None, state
        with DATABASE.transaction(SCOPE) as tx:
            last = tx.history(assigned['task_id'], assigned['step_id'])[-1]
            assert last['state'] == state and last['next_check'] is None


def trace_outage():
    import json
    import os
    import socket
    from datetime import timedelta

    from server.bootstrap import Registry, Worker
    from server.bootstrap.worker import run_once
    from server.state import Database, TraceSink
    from tests.K03.examples import DATABASE, NOW, SCOPE, STEP, advance, envelope, schedule

    os.environ['HEARTS_NOW'] = NOW.isoformat()
    attempts = []
    handled = []

    def unavailable(wire):
        attempts.append(json.loads(wire)['trace_id'])
        left, right = socket.socketpair()
        with left, right:
            left.settimeout(0.05)
            left.sendall(wire)
            left.recv(1)  # Receiver accepts the bytes but never acknowledges them.

    def finish(scope, step, worker):
        handled.append(step['task_id'])
        with registry.database.transaction(scope) as tx:
            advance(tx, dict(step, state_revision=3, state='succeeded', checkpoint='stored'), worker)

    registry = Registry()
    registry.database.trace_sink = TraceSink(lambda scope: envelope('aggregate'), unavailable)
    registry.workers['recheck'] = Worker(lambda: [SCOPE], finish, timedelta(minutes=1))
    with DATABASE.transaction(SCOPE) as tx:
        schedule(tx, 'during-outage')
    assert run_once(registry, 'original')
    os.environ['HEARTS_NOW'] = (NOW + timedelta(minutes=2)).isoformat()
    assert not run_once(registry, 'replacement')
    assert handled == ['during-outage']
    assert len(attempts) == len(set(attempts)) == 2
    with Database().transaction(SCOPE) as tx:
        assert tx.history('during-outage', STEP[1])[-1]['state'] == 'succeeded'
        gaps = tx.traces(envelope('aggregate'), pending_only=True)
        assert {row['trace_id'] for row in gaps} == set(attempts)


if __name__ == '__main__':
    missing_owner()
    from tests.K03.fixture import cluster, compose
    with cluster():
        compose('run', '--rm', '-T', 'api', 'python', '-c',
                'from tests.K03.negative import loss_and_isolation, terminal_restart, trace_outage; '
                'loss_and_isolation(); terminal_restart(); trace_outage()')
    print('precommit loss, scope isolation and stale assignments passed; '
          '2 H10 timeout gaps persisted, 1 handler completion, 0 replays')
