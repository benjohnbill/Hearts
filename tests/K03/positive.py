from pathlib import Path
from tempfile import TemporaryDirectory


def database_upgrades():
    import psycopg
    from server.migrations.index import migrate

    with psycopg.connect(autocommit=True) as admin:
        admin.execute('CREATE DATABASE clean_install')
        admin.execute('CREATE DATABASE prior_install')
    with TemporaryDirectory() as directory, psycopg.connect(dbname='prior_install') as prior:
        root = Path(directory)
        (root / 'Z01').mkdir()
        (root / 'Z01/manifest').write_text('{"depends_on":[],"files":["base.sql"]}')
        (root / 'Z01/base.sql').write_text('CREATE TABLE pending (revision int);')
        migrate(prior, root)
        prior.execute('INSERT INTO pending VALUES (8)')
        prior.commit()
        (root / 'A01').mkdir()
        (root / 'A01/manifest').write_text('{"depends_on":["Z01"],"files":["upgrade.sql"]}')
        (root / 'A01/upgrade.sql').write_text('ALTER TABLE pending ADD COLUMN wake timestamptz;')
        with psycopg.connect(dbname='clean_install') as clean:
            migrate(clean, root)
            clean.execute('INSERT INTO pending (revision, wake) VALUES (3, NULL)')
            assert clean.execute('SELECT revision, wake FROM pending').fetchall() == [(3, None)]
        migrate(prior, root)
        migrate(prior, root)
        assert prior.execute('SELECT revision, wake FROM pending').fetchall() == [(8, None)]


def web_status():
    import os
    import shutil
    import subprocess
    from tests.C00.browser import build
    from tests.K03.fixture import compose

    web = build()
    shutil.copy('tests/K03/status.mjs', web)
    endpoint = compose('port', 'api', '8000', capture_output=True, text=True).stdout.strip()
    subprocess.run(['node', 'status.mjs'], cwd=web, check=True,
                   env={**os.environ, 'HEARTS_API': 'http://' + endpoint})


if __name__ == '__main__':
    import os
    import subprocess
    from datetime import datetime, timedelta
    from tests.K03.fixture import cluster, compose

    os.environ['HEARTS_EXTENSION'] = '/app/tests/K03/extensions'
    with cluster():
        compose('run', '--rm', '-T', 'migrate', 'python', '-c',
                'from tests.K03.positive import database_upgrades; database_upgrades()')
        initial = compose('run', '--rm', '-T', 'api', 'python', '-c',
                          'from tests.K03.examples import persisted; persisted()', stdout=subprocess.PIPE, text=True)
        assert 'H10 received' not in initial.stdout
        compose('up', '--detach', '--wait', '--wait-timeout', '20', 'api')

        def read_status(revision):
            compose('exec', '-T', 'api', 'python', '-c',
                    f'from tests.K03.control import status; status({revision})')

        def run_worker(clock, exit_code):
            run = compose('run', '--rm', '-T', '-e', f'HEARTS_NOW={clock}', 'worker',
                          'python', '-m', 'server.bootstrap.worker', '--once',
                          check=False, stdout=subprocess.PIPE, text=True)
            assert run.returncode == exit_code
            assert 'H10 received' not in run.stdout

        def publish(receipts, applied, *, drop=False):
            flags = ['-e', 'DROP_RECEIPT=1'] if drop else []
            run = compose('run', '--rm', '-T', *flags, 'publisher', 'python', '-m', 'server.bootstrap.publisher',
                          '--once', check=False, stdout=subprocess.PIPE, text=True)
            assert run.returncode == (74 if drop else 0)
            assert run.stdout.splitlines().count('H10 received') == receipts
            assert run.stdout.splitlines().count('H10 applied') == applied

        read_status(1)
        run_worker(os.environ['HEARTS_NOW'], 73)
        publish(1, 1, drop=True)
        publish(2, 1)  # Redelivery reaches the restarted receiver; only the other attempt applies.
        read_status(2)
        recovery = datetime.fromisoformat(os.environ['HEARTS_NOW']) + timedelta(minutes=1)
        run_worker(recovery.isoformat(), 0)
        read_status(4)
        publish(2, 2)
        publish(0, 0)  # A restarted publisher has no acknowledged work to repeat.
        compose('run', '--rm', '-T', 'migrate', 'python', '-c', '''
import psycopg
with psycopg.connect() as admin:
    counts = admin.execute("""
        SELECT count(*), count(cost), count(DISTINCT trace_id) FROM trace_receipt
    """).fetchone()
    assert counts == (4, 0, 4), counts
print('5 H10 deliveries, 4 distinct durable applications, 0 fabricated costs')
''')
        web_status()
    print('clean install, upgrade, trace receipt, worker loss and 4 ordered revisions passed')
