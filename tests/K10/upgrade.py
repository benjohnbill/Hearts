"""Build a prior database from K03's installed schema, ACLs and migration receipts."""
from unittest import TestCase


def prior_database():
    from tests.K03.fixture import compose

    # The login role is cluster-wide; replaying K03's CREATE ROLE in a second
    # database would not test an upgrade. Move the actual K03 tables instead.
    def postgres(*command, **kwargs):
        return compose('exec', '-T', 'postgres', *command, **kwargs)

    postgres('createdb', '-U', 'postgres', 'prior')
    schema = postgres('pg_dump', '-U', 'postgres', '-d', 'hearts', '--schema-only',
                      '-t', 'public.step_state', '-t', 'public.trace_receipt', '-t', 'hearts_admin.migrations',
                      capture_output=True).stdout
    postgres('psql', '-Xq', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'prior',
             input=b'CREATE SCHEMA hearts_admin;\n' + schema)


def prior_attempts(connection, database):
    """Install through K10/006, then reproduce its two unsafe decisions as the app."""
    import json
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from server.gates import bind, dispatch
    from server.migrations.index import ROOT, migrate
    from tests.K03.examples import NOW, SCOPE
    from tests.K10.attempts import approval

    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / 'K03').symlink_to(ROOT / 'K03')
        (root / 'K10').mkdir()
        manifest = json.loads((ROOT / 'K10/manifest').read_text())
        manifest['files'] = manifest['files'][:manifest['files'].index('006_attempts.sql') + 1]
        (root / 'K10/manifest').write_text(json.dumps(manifest))
        for name in manifest['files']:
            (root / 'K10' / name).symlink_to(ROOT / 'K10' / name)
        migrate(connection, root)
    with database.transaction(SCOPE) as tx:
        bind(tx, 'original', 'legacy')
        dispatch(tx, approval(tx, 'original', 'legacy'), 'first')
        tx.connection.execute('''
            INSERT INTO prevention.terminal (operation_key, attempt_id, proof_ref, recorded_at)
            VALUES ('legacy', 'first', 'untrusted', %s)
        ''', (NOW,))
        tx.connection.execute('''
            INSERT INTO prevention.delivery (delivery_id, device, reference, proposal_id, revision,
                consent_version, transport, dedup_key, outcome, withdrawn, removed)
            VALUES ('late', 'phone', 'opaque', 'proposal', 1, 1, 'push', 'late', 'unknown', true, true)
        ''')


class Upgrade(TestCase):
    def test_prior_wake_survives_upgrade_and_replay(self):
        import psycopg
        from server.bootstrap import discover
        from server.gates import Ref, prevent, require
        from server.migrations.index import migrate
        from server.state import Database
        from tests.K03.examples import SCOPE, STEP, schedule
        from tests.K10.security import check_schema

        # Local Compose only admits TCP to hearts. Use the migration socket for
        # this isolated copy and drop to the runtime role for every application use.
        runtime = "dbname=prior options='-c role=hearts_app'"
        with psycopg.connect() as source, psycopg.connect(dbname='prior', autocommit=True) as prior:
            # Copy the receipt for the cluster-wide role creation too, never
            # the receipts for K10 tables, policies or per-database grants.
            with source.cursor().copy("""
                COPY (SELECT * FROM hearts_admin.migrations
                      WHERE name LIKE 'K03/%' OR name = 'K10/007_consumers.sql') TO STDOUT
            """) as rows:
                with prior.cursor().copy('COPY hearts_admin.migrations FROM STDIN') as target:
                    for row in rows:
                        target.write(row)
            with Database(runtime).transaction(SCOPE) as tx:
                self.assertEqual(tx.connection.execute('SELECT current_user').fetchone(), ('hearts_app',))
                schedule(tx)
            prior_attempts(prior, Database(runtime))
            migrate(prior)
            registry = discover()
            db = registry.database
            db.dsn = runtime
            with db.transaction(SCOPE) as tx:
                self.assertFalse(tx.connection.execute('SELECT 1 FROM prevention.terminal').fetchone())
                self.assertIn('late', registry.outbox.pending_withdrawals(tx))
                self.assertNotIn('late', registry.outbox.pending(tx))
                prevent(tx, Ref('delete', 'before-replay'))
            migrate(prior)
            check_schema(prior)
            with db.transaction(SCOPE) as tx:
                self.assertEqual(tx.history(*STEP)[0]['state'], 'waiting')
            with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
                require(tx, Ref('delete', 'before-replay'))
