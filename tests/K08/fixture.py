from contextlib import contextmanager


@contextmanager
def refuse_removal():
    """Have Docker actually refuse one removal, and inspect the surviving disposable guest."""
    import subprocess
    from unittest.mock import patch

    run_command = subprocess.run
    leftovers = []

    def docker(args, **options):
        if args[:3] == ['docker', 'rm', '-f'] and not leftovers:
            leftovers.append(args[3])
            return run_command(['docker', 'rm', args[3]], **options)
        return run_command(args, **options)

    try:
        with patch('subprocess.run', docker):
            yield
        name, = leftovers
        run_command(['docker', 'exec', name, 'python', '-I', '-c',
                     "from pathlib import Path; assert Path('/tmp/note').read_text() == 'old'"], check=True)
    finally:
        for name in leftovers:
            run_command(['docker', 'rm', '-f', name], check=True)


@contextmanager
def download_storage():
    """Read the disposable file through Docker, independently of browser state or the worker API."""
    import os
    import subprocess
    from unittest.mock import patch

    command = subprocess.run
    checks = []
    inspect = '''
from pathlib import Path
file = Path('/tmp/downloads/draft.txt')
print('present' if file.read_bytes() == b'first' else 'wrong') if file.exists() else print('absent')
'''

    def docker(args, **options):
        if args[:3] == ['docker', 'rm', '-f']:
            guests = command(['docker', 'ps', '--format', '{{.Names}}',
                              '--filter', 'label=com.docker.compose.project=' + os.environ['COMPOSE_PROJECT_NAME'],
                              '--filter', 'label=com.docker.compose.service=sandbox'],
                             check=True, capture_output=True, text=True).stdout.split()
            if len(guests) == 2:
                guests.remove(args[3])
                checks.append(tuple(command(['docker', 'exec', name, 'python', '-I', '-c', inspect],
                                            check=True, capture_output=True, text=True).stdout.strip()
                                    for name in (guests[0], args[3])))
        return command(args, **options)

    with patch('subprocess.run', docker):
        yield
    assert checks == [('present', 'absent')] * 4, checks


@contextmanager
def admission_effects():
    """Observe the actual command or download, even when all worker results are suppressed."""
    import subprocess
    from unittest.mock import patch

    command = subprocess.run
    receipts = []
    inspect = '''
from pathlib import Path
file = Path('/tmp/downloads/marker.txt')
print(file.read_text() if file.exists() else 'absent')
'''

    def docker(args, **options):
        if args[:3] == ['docker', 'rm', '-f']:
            receipts.append(command(['docker', 'exec', args[3], 'python', '-I', '-c', inspect],
                                    check=True, capture_output=True, text=True).stdout.strip())
        return command(args, **options)

    with patch('subprocess.run', docker):
        yield
    assert receipts == ['absent', 'admitted', 'absent', 'admitted', 'absent', 'absent'] * 2, receipts


@contextmanager
def oversized_reports():
    """Fault only the Docker report. Never relax a running guest's limits."""
    import json
    import subprocess
    from unittest.mock import patch

    reports = iter([('Memory', 536870913), ('MemorySwap', -1), ('NanoCpus', 1000000001), ('PidsLimit', 257)])
    inspect = subprocess.check_output

    def capture(args, **options):
        raw = inspect(args, **options)
        if args[:2] != ['docker', 'inspect']:
            return raw
        guest, = json.loads(raw)
        limits = guest['HostConfig']
        assert (limits['Memory'], limits['MemorySwap'], limits['NanoCpus'], limits['PidsLimit']) == (
            536870912, 536870912, 1000000000, 256)
        key, value = next(reports)
        limits[key] = value
        return json.dumps([guest]).encode()

    with patch('subprocess.check_output', capture):
        yield
    assert list(reports) == []


def run(module):
    from tests.K03.fixture import cluster, compose
    from server.sandbox.host import runtime

    import os
    from pathlib import Path

    def counts(mode='counts'):
        result = compose('exec', '-T', 'isolation-canary', 'python', '-I', '/canaries.py', mode,
                         capture_output=True, text=True)
        address, metadata, database = result.stdout.split()
        return address, int(metadata), int(database)

    if module == 'negative':
        os.environ['COMPOSE_FILE'] += os.pathsep + str(Path(__file__).with_name('canaries.yaml'))

    with cluster(), runtime(browser=module == 'positive') as mount:
        args = ('run', '-T', '--rm', '-v', mount, 'worker', 'python', '-m', 'unittest', '-v')
        if module == 'negative':
            with oversized_reports():
                compose(*args, 'tests.K08.negative.ResourceBounds')
            with refuse_removal():
                compose(*args, 'tests.K08.negative.Cleanup')
            compose('up', '-d', '--wait', 'isolation-canary')
            address, metadata, database = counts('controls')
            assert (metadata, database) == (1, 1)
            compose('run', '-T', '--rm', '-v', mount, '-e', f'CANARY={address}', 'worker',
                    'python', '-m', 'unittest', '-v', 'tests.K08.negative.Refusals')
            assert counts() == (address, 1, 1)
            assert counts('controls') == (address, 2, 2)
            # Simulate an accidental Compose override; never actually supply a credential.
            override = Path(os.environ['HEARTS_FIXTURE']) / 'unexpected.yaml'
            override.write_text('services:\n  sandbox:\n    environment:\n      INTERNAL_DATA: canary\n')
            os.environ['COMPOSE_FILE'] += os.pathsep + str(override)
            compose(*args, 'tests.K08.negative.Drift')
        else:
            with admission_effects():
                compose(*args, 'tests.K08.admission')
            with download_storage():
                compose(*args, 'tests.K08.positive')


def assigned(task, *, scope=None):
    from datetime import timedelta
    from server.bootstrap import discover
    from server.gates import Ref
    from tests.K03.examples import NOW, SCOPE, envelope

    registry = discover()
    scope = scope or SCOPE
    record = dict(envelope('compare'), handoff='H07', task_id=task, step_id='prepare', operation_key=task,
                  owner_id=scope.owner_id, requester_id=scope.requester_id, agent_id=scope.agent_id,
                  state_revision=1, assignment_revision=1, state='waiting', checkpoint='before-check',
                  control_holder=scope.agent_id, wait_reason='due', next_check=NOW.isoformat())
    with registry.database.transaction(scope) as tx:
        tx.schedule(record, handler='example')
    claim = registry.database.claim(scope, handler='example', worker_id='worker', lease=timedelta(minutes=2))

    def authorize(tx, step, operation):
        if tx.scope != scope or step != claim or operation.destination not in ('python', 'https://apply.test'):
            raise PermissionError('unapproved example')
        return (Ref('session', record['device_session']), Ref('revoke', task))

    registry.policies['sandbox'] = authorize
    return registry.sandbox(scope, claim, 'worker')
