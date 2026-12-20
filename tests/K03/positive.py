from pathlib import Path
from tempfile import TemporaryDirectory


def ordered_install():
    from server.migrations.index import plan

    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / 'A01').mkdir()
        (root / 'Z01').mkdir()
        (root / 'A01/manifest').write_text('{"depends_on":["Z01"],"files":["child.sql"]}')
        (root / 'Z01/manifest').write_text('{"depends_on":[],"files":["base.sql"]}')
        assert [path.name for path in plan(root)] == ['base.sql', 'child.sql']


def prior_database():
    import psycopg
    from server.migrations.index import migrate

    with TemporaryDirectory() as directory, psycopg.connect() as db:
        root = Path(directory)
        (root / 'Z01').mkdir()
        (root / 'Z01/manifest').write_text('{"depends_on":[],"files":["base.sql"]}')
        (root / 'Z01/base.sql').write_text('CREATE TABLE pending (revision int);')
        migrate(db, root)
        db.execute('INSERT INTO pending VALUES (8)')
        db.commit()
        (root / 'A01').mkdir()
        (root / 'A01/manifest').write_text('{"depends_on":["Z01"],"files":["upgrade.sql"]}')
        (root / 'A01/upgrade.sql').write_text('ALTER TABLE pending ADD COLUMN wake timestamptz;')
        migrate(db, root)
        migrate(db, root)
        assert db.execute('SELECT revision, wake FROM pending').fetchall() == [(8, None)]
        db.execute('DROP TABLE pending')


if __name__ == '__main__':
    import os
    from datetime import datetime, timedelta
    from tests.K03.fixture import cluster, compose

    ordered_install()
    os.environ['HEARTS_EXTENSION'] = '/app/tests/K03/extensions'
    with cluster():
        compose('run', '--rm', '-T', 'migrate', 'python', '-c',
                'from tests.K03.positive import prior_database; prior_database()')
        compose('run', '--rm', '-T', 'api', 'python', '-c',
                'from tests.K03.examples import persisted; persisted()')
        compose('up', '--detach', '--wait', '--wait-timeout', '20', 'api')

        def read_status(revision):
            compose('exec', '-T', 'api', 'python', '-c',
                    f'from tests.K03.control import status; status({revision})')

        read_status(1)
        lost = compose('run', '--rm', '-T', 'worker', 'python', '-m', 'server.bootstrap.worker',
                       '--once', check=False)
        assert lost.returncode == 73
        read_status(2)
        recovery = datetime.fromisoformat(os.environ['HEARTS_NOW']) + timedelta(minutes=1)
        compose('run', '--rm', '-T', '-e', f'HEARTS_NOW={recovery.isoformat()}', 'worker',
                'python', '-m', 'server.bootstrap.worker', '--once')
        read_status(4)
    print('clean install, upgrade, trace receipt, worker loss and 4 ordered revisions passed')
