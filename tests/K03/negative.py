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


if __name__ == '__main__':
    missing_owner()
    from tests.K03.fixture import cluster, compose
    with cluster():
        compose('run', '--rm', '-T', 'api', 'python', '-c',
                'from tests.K03.negative import loss_and_isolation, terminal_restart; '
                'loss_and_isolation(); terminal_restart()')
    print('precommit loss, scope isolation and stale assignments passed')
