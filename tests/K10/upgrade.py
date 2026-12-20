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
            with source.cursor().copy("COPY (SELECT * FROM hearts_admin.migrations WHERE name LIKE 'K03/%') TO STDOUT") as rows:
                with prior.cursor().copy('COPY hearts_admin.migrations FROM STDIN') as target:
                    for row in rows:
                        target.write(row)
            with Database(runtime).transaction(SCOPE) as tx:
                self.assertEqual(tx.connection.execute('SELECT current_user').fetchone(), ('hearts_app',))
                schedule(tx)
            migrate(prior)
            db = discover().database
            db.dsn = runtime
            with db.transaction(SCOPE) as tx:
                prevent(tx, Ref('delete', 'before-replay'))
            migrate(prior)
            check_schema(prior)
            with db.transaction(SCOPE) as tx:
                self.assertEqual(tx.history(*STEP)[0]['state'], 'waiting')
            with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
                require(tx, Ref('delete', 'before-replay'))
