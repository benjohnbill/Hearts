"""Use the caller's authorized K03 transaction. Never hold it over an external call."""
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import NamedTuple

import psycopg

from contracts import core, handoffs
from server.state import Transaction, now


def available(connection):
    """Pin the current store until commit. Do not queue an old read behind a restore."""
    try:
        connection.execute('LOCK TABLE prevention.store, prevention.record, prevention.terminal IN ACCESS SHARE MODE NOWAIT')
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
    # Track the order transaction-locally, including savepoint rollbacks. Never
    # upgrade behind another reader that could be waiting on our account lock.
    mode, = tx.connection.execute("SELECT current_setting('hearts.owner_lock', true)").fetchone()
    if mode == 'shared' and revoke_session:
        raise PermissionError('reserve session withdrawal before authorization')
    if not mode:
        if revoke_session:
            tx.connection.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (tx.scope.owner_id,))
            tx.connection.execute("SET LOCAL hearts.owner_lock = 'exclusive'")
        else:
            tx.connection.execute('SELECT pg_advisory_xact_lock_shared(hashtextextended(%s, 0))', (tx.scope.owner_id,))
            tx.connection.execute("SET LOCAL hearts.owner_lock = 'shared'")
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


def require(tx: Transaction, *refs: Ref, withdrawing_session=False):
    """Check before use. K04 must reserve a session withdrawal on its first check."""
    _account(tx, revoke_session=withdrawing_session)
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


def _lock_operation(tx, task_id, operation_key, refs):
    require(tx, *refs)
    _lock(tx, 'task', task_id)
    _lock(tx, 'operation', operation_key)


def _check_active(tx, task_id, operation_key):
    # A veto blocks new work, not reconciliation of an earlier attempt.
    if tx.connection.execute('''
        SELECT 1 FROM prevention.record WHERE (kind, subject) IN (('stop', %s), ('cancel', %s))
    ''', (task_id, operation_key)).fetchone():
        raise PermissionError('stopped or cancelled')


def require_active(tx: Transaction, task_id: str, operation_key: str, *refs: Ref) -> None:
    """Guard local admission through commit without binding or dispatching an operation."""
    _lock_operation(tx, task_id, operation_key, refs)
    _check_active(tx, task_id, operation_key)


def _operation(tx, record, refs):
    if any(record[key] != getattr(tx.scope, key) for key in ('owner_id', 'requester_id', 'agent_id')):
        raise PermissionError('wrong operation scope')
    task_id, operation_key = record['task_id'], record['operation_key']
    _lock_operation(tx, task_id, operation_key, (Ref('session', record['device_session']), *refs))
    binding = tx.connection.execute('''
        SELECT binding_id FROM operation_gate WHERE task_id = %s AND operation_key = %s
    ''', (task_id, operation_key)).fetchone()
    if not binding:
        raise PermissionError('unbound operation')
    latest = tx.connection.execute('''
        SELECT r.ordinal, r.attempt_id, r.binding_id, r.step_id, r.recorded_at, t.recorded_at
        FROM prevention.record r LEFT JOIN prevention.terminal t
          ON r.binding_id IS NOT NULL
          AND (t.owner_id, t.operation_key, t.attempt_id) = (r.owner_id, r.subject, r.attempt_id)
        WHERE r.kind = 'send' AND r.subject = %s ORDER BY r.ordinal DESC LIMIT 1
    ''', (operation_key,)).fetchone()
    return binding[0], latest


def confirm_non_application(registry, tx: Transaction, result: dict):
    """C08 uses a hearts_reconciler transaction and resolves current D findings under lock."""
    policy = registry.policies.get('terminal')
    if policy is None:
        raise PermissionError('no reconciliation authority')
    require(tx)
    identity = tuple(result[key] for key in ('task_id', 'step_id', 'operation_key', 'attempt_id', 'state_revision'))
    session, authority, refs = policy(tx, identity)
    handoffs.receive('H08', result, session=session, authority=authority, now=now())
    attested = authority['result_disclosures'][identity]
    verified = result.get('receipt_ref') or result.get('restricted_proof') == 'destination_verified'
    if (not verified or attested.get('no_late_effect') is not True
            or result['request_outcome'] != 'not_applied' or result['verdict'] != 'unmet'):
        raise PermissionError('no terminal non-application proof')
    binding, latest = _operation(tx, result, refs)
    if not latest:
        raise PermissionError('missing attempt')
    _, attempt, original, step, started, resolved = latest
    instant = now()
    if (binding != original or step != result['step_id'] or attempt != result['attempt_id'] or resolved is not None
            or not started <= datetime.fromisoformat(result['verified_at']) <= instant):
        raise PermissionError('wrong or already resolved attempt')
    tx.connection.execute('''
        INSERT INTO prevention.terminal (operation_key, attempt_id, recorded_at)
        VALUES (%s, %s, %s)
    ''', (result['operation_key'], attempt, instant))


def dispatch(tx: Transaction, approval: dict, attempt_id: str, *refs: Ref):
    """C07 supplies a currently authorized H06. Commit before any external effect."""
    core.validate('H06', approval)
    binding, latest = _operation(tx, approval, refs)
    task_id, operation_key = approval['task_id'], approval['operation_key']
    approved = datetime.fromisoformat(approval['approved_at'])
    instant = now()
    grant = approval['grant']
    if (approval['change']['account_id'] != tx.scope.account_id
            or not datetime.fromisoformat(grant['valid_from']) <= approved <= instant
            or instant >= min(approved + timedelta(minutes=10), datetime.fromisoformat(approval['expires_at']),
                              datetime.fromisoformat(grant['valid_until']))):
        raise PermissionError('invalid approval window or account')
    _check_active(tx, task_id, operation_key)
    ordinal = 1
    if latest:
        prior, _, _, _, _, resolved = latest
        if resolved is None or approved <= resolved:
            raise PermissionError('possible prior send or stale approval')
        ordinal = prior + 1
    if not tx.connection.execute('''
        INSERT INTO prevention.record (account_id, kind, subject, attempt_id, recorded_at,
                                       ordinal, binding_id, step_id, approval_id)
        VALUES ('', 'send', %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
    ''', (operation_key, attempt_id, instant, ordinal, binding, approval['step_id'], approval['approval_id'])).rowcount:
        raise PermissionError('attempt or approval already consumed')
