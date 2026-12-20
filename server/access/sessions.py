import secrets
from contextlib import contextmanager
from uuid import uuid4

from server.access import grants
from server.access.google import digest
from server.gates import Ref, prevent, require, session_digest, session_lookup
from server.state import Scope, now


def withdraw(tx, ref, source, destination, category):
    prevent(tx, ref)
    return tx.connection.execute('''
        INSERT INTO access_change (subject, source_ref, destination, category, effective_at)
        VALUES (%s,%s,%s,%s,%s) RETURNING revision
    ''', (ref.key, source, destination, category, now())).fetchone()[0]


def revoke_device(tx, actor, device, *, credentials):
    recheck(tx, actor, credentials, withdrawing_session=True)
    if not tx.connection.execute('''
        UPDATE access_device SET revoked_at = %s WHERE device_id = %s AND revoked_at IS NULL
    ''', (now(), device)).rowcount:
        raise PermissionError
    return withdraw(tx, Ref('session', device), device, 'device', 'session')


def rotate(tx, device, credentials):
    generations = recheck(tx, device, credentials, withdrawing_session=True)
    for generation in set(generations):
        withdraw(tx, Ref('session', generation), device, 'device', 'credential')
    return issue(tx, device)


def issue(tx, device):
    value = secrets.token_urlsafe(32)
    tx.connection.execute('INSERT INTO access_credential (digest,device_id,generation) VALUES (%s,%s,%s)',
                          (digest(value), device, str(uuid4())))
    return value


def sign_in(database, owner, expires):
    device = owner + '.' + str(uuid4())
    with database.transaction(Scope(owner, owner, None, 'primary')) as tx:
        require(tx)
        tx.connection.execute('INSERT INTO access_device (device_id,expires_at) VALUES (%s,%s)', (device, expires))
        return device, issue(tx, device)


def _credential(connection):
    row = connection.execute('SELECT owner_id, device_id, generation FROM access_credential').fetchone()
    if not row:
        raise PermissionError
    return row


def resolve(database, value):
    if not value:
        raise PermissionError
    with session_lookup(database, digest(value)) as connection:
        owner, device, generation = _credential(connection)
    with database.transaction(Scope(owner, owner, None, 'primary')) as tx:
        require(tx, Ref('session', device), Ref('session', generation))
        active(tx, device)
    return device


def active(tx, device):
    if not tx.connection.execute('''
        SELECT 1 FROM access_device WHERE device_id = %s AND revoked_at IS NULL AND expires_at > %s
    ''', (device, now())).fetchone():
        raise PermissionError


def recheck(tx, device, credentials, *refs, withdrawing_session=False):
    if not credentials or tx.scope.owner_id != tx.scope.requester_id:
        raise PermissionError
    require(tx, Ref('session', device), *refs, withdrawing_session=withdrawing_session)
    generations = []
    for value in credentials:
        if not value:
            raise PermissionError
        with session_digest(tx, digest(value)) as connection:
            owner, identity, generation = _credential(connection)
        if owner != tx.scope.owner_id or identity != device:
            raise PermissionError
        require(tx, Ref('session', generation))
        generations.append(generation)
    active(tx, device)
    return generations


def identify(database, credentials, account_id, agent_id):
    """Resolve only the row scope. Even a withdrawn credential may identify its own intent."""
    if not credentials or not credentials[0] or account_id == '':
        raise PermissionError
    with session_lookup(database, digest(credentials[0])) as connection:
        owner, device, _ = _credential(connection)
    return Scope(owner, owner, account_id, agent_id), device


@contextmanager
def scoped(database, credentials, account_id, agent_id, *, withdrawing_session=False):
    scope, device = identify(database, credentials, account_id, agent_id)
    with database.transaction(scope) as tx:
        recheck(tx, device, credentials, withdrawing_session=withdrawing_session)
        yield tx, device


@contextmanager
def authenticated(database, credentials, *, account_id=None, agent_id='primary', grant_id=None,
                  withdrawing_session=False):
    if grant_id is None and (account_id is not None or agent_id != 'primary'):
        raise PermissionError
    with scoped(database, credentials, account_id, agent_id, withdrawing_session=withdrawing_session) as (tx, device):
        if grant_id is not None:
            grants.current(tx, grant_id, device=device)
        yield tx, device
