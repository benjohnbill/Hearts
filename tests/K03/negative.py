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
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime, timedelta
    from threading import Event
    from time import monotonic

    from server.bootstrap import Registry, Worker
    from server.bootstrap.worker import run_once
    from server.bootstrap.publisher import publish_once
    from server.state import Database, TraceSink
    from tests.K03.examples import DATABASE, SCOPE, STEP, advance, envelope, schedule
    from tests.K09.wire import Receiver, send

    del os.environ['HEARTS_NOW']  # Only the lease probe needs a wall clock that actually advances.
    attempts = []
    handled = []
    receiving = Event()

    def unavailable(wire):
        attempts.append(json.loads(wire)['trace_id'])
        left, right = socket.socketpair()
        with left, right:
            left.settimeout(2)
            left.sendall(wire)
            receiving.set()
            left.recv(1)  # Receiver accepts the bytes but never acknowledges them.

    def finish(scope, step, worker):
        handled.append(step['task_id'])
        print(f'handler start: {monotonic() - started:.3f}s', flush=True)
        with registry.database.transaction(scope) as tx:
            advance(tx, dict(step, state_revision=3, state='succeeded', checkpoint='stored'), worker)

    registry = Registry()
    registry.database.trace_sink = TraceSink(lambda: [SCOPE], lambda scope: envelope('aggregate'), unavailable)
    registry.workers['recheck'] = Worker(lambda: [SCOPE], finish, timedelta(seconds=1))

    def pending():
        with Database().transaction(SCOPE) as tx:
            return {row['trace_id'] for row in tx.traces(envelope('aggregate'), pending_only=True)}

    before = pending()
    with DATABASE.transaction(SCOPE) as tx:
        schedule(tx, 'during-outage', datetime.now(UTC))
    with ThreadPoolExecutor(max_workers=1) as executor:
        publishing = executor.submit(publish_once, registry)
        assert receiving.wait(5)
        started = monotonic()
        assert run_once(registry, 'original')
        elapsed = monotonic() - started
        assert elapsed < 1 and not publishing.done()
        publishing.result(timeout=5)
        delay = monotonic() - started
        assert delay > 1
    assert not run_once(registry, 'replacement')
    assert handled == ['during-outage']
    gaps = pending()
    assert len(attempts) == 1 and attempts[0] in gaps
    assert len(gaps - before) == 3
    recovered = Registry()
    received = []

    def apply(record):
        with Database().transaction(SCOPE) as tx:
            assert tx.receive_trace(record)
        received.append(record['trace_id'])

    with Receiver(consume=apply) as peer:
        recovered.database.trace_sink = TraceSink(lambda: [SCOPE], lambda scope: envelope('aggregate'),
                                                  lambda wire: send(peer, 'H10', wire, 200))
        publish_once(recovered)
        publish_once(recovered)
    assert set(received) == gaps and len(received) == len(gaps) and not pending()
    assert not run_once(registry, 'after-receipt') and handled == ['during-outage']
    with Database().transaction(SCOPE) as tx:
        assert tx.history('during-outage', STEP[1])[-1]['state'] == 'succeeded'
    print(f'claim and handler: {elapsed:.3f}s; publisher timeout: {delay:.3f}s; '
          '3 durable pending traces recovered, 1 handler completion, 0 replays')


def revoked_progress():
    from tests.K01.checks import request
    from tests.K03.examples import STEP
    import psycopg

    url = 'http://127.0.0.1:8000'
    path = '/v1/tasks/%s/steps/%s' % STEP
    denials = []
    for suffix in ('', '/history'):
        with psycopg.connect() as db:
            db.execute('UPDATE fixture_access SET active = true, withdraw = false')
        allowed = request(url, path + suffix, session='rotation-a', cookie='rotation-b')
        assert allowed[0] == 200
        for slot in ('grant', 'header', 'cookie'):
            with psycopg.connect() as db:
                db.execute('UPDATE fixture_access SET active = true, withdraw = slot = %s', (slot,))
            result = request(url, path + suffix, session='rotation-a', cookie='rotation-b')
            if result != (403, {'code': 'not_permitted'}):
                denials.append((suffix, slot, result[0]))
            if slot != 'grant':
                # The other credential still authenticates the same device.
                remaining = {'session': 'rotation-a'} if slot == 'cookie' else {
                    'session': None, 'cookie': 'rotation-b'}
                assert request(url, path + suffix, **remaining) == allowed
    assert not denials, denials
    print('6 withdrawals blocked at use, 6 same-transaction reads allowed')


if __name__ == '__main__':
    missing_owner()
    from tests.K03.fixture import cluster, compose
    with cluster():
        compose('run', '--rm', '-T', 'api', 'python', '-c',
                'from tests.K03.negative import loss_and_isolation, terminal_restart, trace_outage; '
                'loss_and_isolation(); terminal_restart(); trace_outage()')
        import os
        os.environ['HEARTS_EXTENSION'] = '/app/tests/K03/extensions'
        compose('run', '--rm', '-T', 'migrate', 'python', '-c', '''
import psycopg
with psycopg.connect() as admin:
    admin.execute("""
        CREATE TABLE fixture_access (slot text PRIMARY KEY, active boolean, withdraw boolean);
        INSERT INTO fixture_access(slot) VALUES ('grant'), ('header'), ('cookie');
        GRANT SELECT, UPDATE ON fixture_access TO hearts_app;
        CREATE POLICY checked_at_use ON step_state AS RESTRICTIVE FOR SELECT TO hearts_app
            USING (current_setting('fixture.can_read', true) = 'yes');
    """)
''')
        compose('up', '--detach', '--wait', '--wait-timeout', '20', 'api')
        compose('exec', '-T', 'api', 'python', '-c',
                'from tests.K03.negative import revoked_progress; revoked_progress()')
    print('precommit loss, scope isolation and stale assignments passed')
