"""Registered policies. Resource permissions come from the trusted source adapter, never HTTP claims."""
from cryptography.fernet import InvalidToken

from server.access import grants, sessions
from server.gates import Ref, require
from server.state import now


MAIL_CHILDREN = {'headers.invite', 'headers.subject', 'headers.author_zone', 'body.start', 'body.corrects'}
READ_FIELDS = MAIL_CHILDREN.union(grants.FIELDS['calendar'], ['headers', 'body'])


def covered(permitted, fields):
    return bool(permitted and fields) and all(
        field in permitted or (field in MAIL_CHILDREN and field.partition('.')[0] in permitted)
        for field in fields)


def authority(registry, tx, device, grant_id, *, credentials, source_ref, data_type, operation, purpose, recipient,
              channel, destination, fields, resource_fields):
    sessions.recheck(tx, device, credentials, Ref('revoke', grant_id))
    current = grants.current(tx, grant_id, device=device)
    terms = current['grant']
    scope = tx.scope
    key = (scope.owner_id, scope.account_id, source_ref)
    if (current['source_ref'] != source_ref or current['operation'] != operation
            or current['data_type'] != data_type or terms['purpose'] != purpose
            or terms['audience'] != recipient or terms['channel'] != channel or terms['destination'] != destination
            or not covered(terms['allowed_fields'], fields) or not resource_fields
            or not covered(resource_fields.get(key), fields)):
        raise PermissionError
    if current['parent_id'] and not covered(resource_fields[key], terms['allowed_fields']):
        raise PermissionError
    if operation == 'model':
        eligible = registry.policies.get('model_eligibility')
        if not current['off_korea'] or not eligible or eligible(tx, current) is not True:
            raise PermissionError
    kinds = ('H01', 'H02', 'H02Reply') if operation in ('headers', 'calendar', 'body', 'supplied') else ()
    return dict(requester_id=scope.requester_id, owner_id=scope.owner_id, agent_id=scope.agent_id,
                roles=['owner'], accounts=[scope.account_id], device_sessions=[device], grants=[terms],
                source_fields={key: list(fields)}, destinations=[destination],
                purposes={kind: [purpose] for kind in kinds})


def account_request(registry, credentials, *, account_id, agent_id, grant_id, send, **use):
    """Commit history and authorization before one read. Never release a late, withdrawn response."""
    operation, fields = use['operation'], use['fields']
    if (not account_id or operation not in ('headers', 'body', 'calendar') or not fields
            or not set(fields) <= READ_FIELDS):
        raise PermissionError
    database = registry.database
    with sessions.scoped(database, credentials, account_id, agent_id) as (tx, device):
        # Never log arbitrary source names, provider messages or unsupported field names.
        credential = None
        try:
            authority(registry, tx, device, grant_id, credentials=credentials, **use)
            sealed, = tx.connection.execute('SELECT sealed FROM access_grant WHERE grant_id = %s',
                                            (grant_id,)).fetchone()
            if registry.google.vault and sealed:
                credential = registry.google.vault.decrypt(sealed).decode()
        except (PermissionError, InvalidToken):
            pass  # The refusal itself is durable and is not counted as an attempted read.
        key, = tx.connection.execute('''
            INSERT INTO access_history (requested_at,operation,fields,outcome) VALUES (%s,%s,%s,%s)
            RETURNING request_id
        ''', (now(), operation, list(fields), 'pending' if credential else 'blocked')).fetchone()
    if not credential:
        raise PermissionError
    outcome, result = send(credential, use['source_ref'], tuple(fields))
    if outcome not in ('succeeded', 'failed'):
        return None  # No definite result; an interrupted call is also left pending.
    with database.transaction(tx.scope) as finish:
        require(finish)
        finish.connection.execute('UPDATE access_history SET outcome = %s WHERE request_id = %s', (outcome, key))
    if outcome == 'succeeded':
        with database.transaction(tx.scope) as check:
            authority(registry, check, device, grant_id, credentials=credentials, **use)
            return result
    return None
