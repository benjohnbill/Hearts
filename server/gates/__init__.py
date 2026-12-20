"""Use the caller's authorized K03 transaction. Never hold it over an external call."""
from contextlib import contextmanager
from typing import NamedTuple

import psycopg

from server.state import Transaction, now


def available(connection):
    """Pin the current store until commit. Do not queue an old read behind a restore."""
    try:
        connection.execute('LOCK TABLE prevention.store, prevention.record IN ACCESS SHARE MODE NOWAIT')
        if not connection.execute('SELECT 1 FROM prevention.store WHERE initialized').fetchone():
            raise PermissionError('uninitialized prevention store')
    except psycopg.Error as error:
        raise PermissionError('unavailable prevention store') from error


@contextmanager
def restore(connection):
    """For the migration role: replace only business data, atomically with reconciliation."""
    with connection.transaction():
        connection.execute('LOCK TABLE prevention.store IN ACCESS EXCLUSIVE MODE')
        available(connection)
        yield 'public'


@contextmanager
def _lookup(connection, digest):
    if not digest or not digest.strip():
        raise PermissionError('missing session digest')
    # Release, don't roll back, the savepoint on success: the credential and
    # grant locks must live through the protected read in the outer transaction.
    with connection.transaction():
        previous, = connection.execute("SELECT current_setting('hearts.session_digest', true)").fetchone()
        connection.execute("SELECT set_config('hearts.session_digest', %s, true)", (digest,))
        yield connection
        connection.execute("SELECT set_config('hearts.session_digest', %s, true)", (previous or '',))


@contextmanager
def session_lookup(database, digest):
    """Before identity resolution only the K04 digest policy should admit a row."""
    with psycopg.connect(database.dsn) as connection, connection.transaction():
        connection.execute('SET TRANSACTION READ ONLY')
        available(connection)
        with _lookup(connection, digest):
            yield connection


def session_digest(tx: Transaction, digest):
    """Recheck a presented credential in the already authorized transaction."""
    return _lookup(tx.connection, digest)


class Ref(NamedTuple):
    """Opaque, generation-specific grant, source or sharing identifiers, never content."""
    kind: str
    key: str


def _account(tx, *, revoke_session=False):
    # Owner-wide session revocation conflicts with all users of that session, even
    # when the device is working on a different account. Account locks use the
    # separate two-integer key space. A hash collision only adds contention.
    if revoke_session:
        tx.connection.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (tx.scope.owner_id,))
    else:
        tx.connection.execute('SELECT pg_advisory_xact_lock_shared(hashtextextended(%s, 0))', (tx.scope.owner_id,))
    tx.connection.execute('SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))',
                          (tx.scope.owner_id, tx.scope.account_id or ''))


def _target(tx, ref):
    if ref.kind not in ('session', 'revoke', 'delete', 'unshare') or not ref.key.strip():
        raise PermissionError('unresolved dependency')
    return '' if ref.kind == 'session' else tx.scope.account_id or ''


def prevent(tx: Transaction, ref: Ref):
    _account(tx, revoke_session=ref.kind == 'session')
    tx.connection.execute('''
        INSERT INTO prevention.record (account_id, kind, subject, recorded_at)
        VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
    ''', (_target(tx, ref), *ref, now()))


def require(tx: Transaction, *refs: Ref):
    """Check the dependencies of this read, reindex or send while holding the account lock."""
    _account(tx)
    for ref in refs:
        if tx.connection.execute('''
            SELECT 1 FROM prevention.record WHERE account_id = %s AND kind = %s AND subject = %s
        ''', (_target(tx, ref), *ref)).fetchone():
            raise PermissionError('use prevented')


def _lock(tx, kind, key):
    if not key or not key.strip():
        raise PermissionError('unresolved gate')
    tx.connection.execute('''
        SELECT pg_advisory_xact_lock(hashtextextended(
            json_build_array(%s::text, %s::text, %s::text)::text, 1))
    ''', (tx.scope.owner_id, kind, key))


def _block(tx, kind, subject):
    tx.connection.execute('''
        INSERT INTO prevention.record (account_id, kind, subject, recorded_at)
        VALUES ('', %s, %s, %s) ON CONFLICT DO NOTHING
    ''', (kind, subject, now()))
    return tx.connection.execute('''
        SELECT recorded_at FROM prevention.record WHERE kind = %s AND subject = %s
    ''', (kind, subject)).fetchone()[0]


def stop(tx: Transaction, task_id: str):
    """Only acknowledge the first recording time after the caller commits."""
    _lock(tx, 'task', task_id)
    return _block(tx, 'stop', task_id)


def cancel(tx: Transaction, operation_key: str):
    _lock(tx, 'operation', operation_key)
    return _block(tx, 'cancel', operation_key)


def bind(tx: Transaction, task_id: str, operation_key: str):
    """C05 persists the authorized link and the gate in one transaction."""
    tx.connection.execute('''
        INSERT INTO operation_gate (task_id, operation_key) VALUES (%s, %s) ON CONFLICT DO NOTHING
    ''', (task_id, operation_key))


def dispatch(tx: Transaction, task_id: str, operation_key: str, attempt_id: str, *refs: Ref):
    """C07: under all gates record a possible send before any external effect."""
    require(tx, *refs)
    _lock(tx, 'task', task_id)
    _lock(tx, 'operation', operation_key)
    if tx.connection.execute('''
        SELECT 1 FROM prevention.record WHERE (kind, subject) IN (('stop', %s), ('cancel', %s))
    ''', (task_id, operation_key)).fetchone():
        raise PermissionError('stopped or cancelled')
    if not tx.connection.execute('''
        SELECT 1 FROM operation_gate WHERE task_id = %s AND operation_key = %s
    ''', (task_id, operation_key)).fetchone():
        raise PermissionError('unbound operation')
    if not tx.connection.execute('''
        INSERT INTO prevention.record (account_id, kind, subject, attempt_id, recorded_at)
        VALUES ('', 'send', %s, %s, %s) ON CONFLICT DO NOTHING
    ''', (operation_key, attempt_id, now())).rowcount:
        raise PermissionError('possible prior send')
