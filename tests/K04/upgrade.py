"""Rebuild the K10 predecessor, retaining its prevention store across K04 install and replay."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import psycopg

from server.bootstrap import discover
from server.gates import Ref, prevent, require
from server.migrations.index import ROOT, migrate
from tests.K03.examples import SCOPE
from tests.K04.fixture import fixture, route, run
from tests.K10.security import check_schema


def install_and_preserve():
    with psycopg.connect() as source, psycopg.connect(dbname='prior', autocommit=True) as prior:
        # Role creation is cluster-wide. All other K10 database objects must actually run.
        with source.cursor().copy('''
            COPY (SELECT * FROM hearts_admin.migrations
                  WHERE name LIKE 'K03/%' OR name = 'K10/007_consumers.sql') TO STDOUT
        ''') as rows, prior.cursor().copy('COPY hearts_admin.migrations FROM STDIN') as target:
            for row in rows:
                target.write(row)
        with TemporaryDirectory() as directory:
            predecessor = Path(directory)
            for name in ('K03', 'K10'):
                (predecessor / name).symlink_to(ROOT / name)
            migrate(prior, predecessor)
            db = discover().database
            db.dsn = RUNTIME
            with db.transaction(SCOPE) as tx:
                prevent(tx, Ref('revoke', 'previous'))
            (predecessor / 'K04').symlink_to(ROOT / 'K04')
            migrate(prior, predecessor)
            migrate(prior, predecessor)
            check_schema(prior)
            with TestCase().assertRaises(PermissionError), db.transaction(SCOPE) as tx:
                require(tx, Ref('revoke', 'previous'))


def atomic_prevention():
    with psycopg.connect(dbname='prior', autocommit=True) as admin, fixture(RUNTIME) as (registry, client):
        client.login('upgrade')
        grant = client.connect()['grants'][0]
        values = (client.credential,)
        settings = '/v1/access/settings'
        admin.execute('REVOKE INSERT ON prevention.record FROM hearts_app')
        try:
            client.revoke(grant, expected=503)
            assert grant in client.call(settings)['grants']
            with registry.policies['authenticated'](values, **route(grant)) as (tx, device):
                assert not registry.policies['pending_changes'](tx, device, credentials=values)
        finally:
            admin.execute('GRANT INSERT ON prevention.record TO hearts_app')
        client.revoke(grant)
        # Simulate an old business snapshot. The prevention schema is not restored.
        admin.execute('UPDATE access_grant SET withdrawn_at=NULL WHERE grant_id=%s', (grant['grant_id'],))
        assert grant not in client.call(settings)['grants']
        with TestCase().assertRaises(PermissionError), registry.policies['authenticated'](values, **route(grant)):
            raise AssertionError('restored grant admitted')
        with admin.transaction():
            admin.execute('LOCK TABLE prevention.store IN ACCESS EXCLUSIVE MODE')
            client.call(settings, expected=403)


RUNTIME = "dbname=prior options='-c role=hearts_app'"
if __name__ == '__main__':
    run(install_and_preserve, atomic_prevention)
