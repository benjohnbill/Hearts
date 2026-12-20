"""Registered policies. Resource permissions come from the trusted source adapter, never HTTP claims."""
import json

from cryptography.fernet import InvalidToken

from server.access import grants, sessions
from server.access.directory import require_recipient
from server.access.google import digest
from server.gates import Ref, require
from server.state import now


MAIL_CHILDREN = {'headers.invite', 'headers.subject', 'headers.author_zone', 'body.start', 'body.corrects'}
READ_FIELDS = MAIL_CHILDREN.union(grants.FIELDS['calendar'], ['headers', 'body'])


def covered(permitted, fields):
    return bool(permitted and fields) and all(
        field in permitted or (field in MAIL_CHILDREN and field.partition('.')[0] in permitted)
        for field in fields)


def authority(registry, tx, device, grant_id, *, credentials, source_ref, data_type, operation, purpose, recipient,
              channel, destination, fields, resource_fields, dependencies=None):
    sessions.recheck(tx, device, credentials, Ref('revoke', grant_id))
    current = grants.current(tx, grant_id, device=device)
    terms = current['grant']
    scope = tx.scope
    key = (scope.owner_id, scope.account_id, source_ref)
    if (current['source_ref'] != source_ref or current['operation'] != operation
            or current['data_type'] != data_type or terms['purpose'] != purpose
            or terms['audience'] != recipient or terms['channel'] != channel or terms['destination'] != destination
            or not covered(terms['allowed_fields'], fields) or not resource_fields):
        raise PermissionError
    required = {field: inputs for field, inputs in current['dependencies'].items() if field in fields}
    if required != (dependencies or {}):
        raise PermissionError
    originals = {name for field in fields for name in required.get(field, [field])}
    if not covered(resource_fields.get(key), originals):
        raise PermissionError
    if operation == 'share':
        require_recipient(registry, tx, recipient, channel, destination)
    if operation == 'model':
        eligible = registry.policies.get('model_eligibility')
        if not current['off_korea'] or not eligible or eligible(tx, current) is not True:
            raise PermissionError
    # Collection authorizes a source, not cloud processing. A supplied item
    # already carries its explicit direct AWS consent.
    kinds = ('H01', 'H02', 'H02Reply') if operation in ('aws', 'supplied') else ()
    return dict(requester_id=scope.requester_id, owner_id=scope.owner_id, agent_id=scope.agent_id,
                parent_id=current['parent_id'],
                roles=['owner'], accounts=[scope.account_id], device_sessions=[device], grants=[terms],
                source_fields={key: list(fields)}, destinations=[destination],
                purposes={kind: [purpose] for kind in kinds})


def _account_use(registry, tx, device, generation, *, credentials, aws_grant_id=None, **use):
    if not aws_grant_id:
        raise PermissionError
    authority(registry, tx, device, generation, credentials=credentials, **use)
    cloud = authority(registry, tx, device, aws_grant_id, credentials=credentials, **dict(
        use, operation='aws', recipient='hearts', channel='internal', destination='aws'))
    if cloud['parent_id'] != generation:
        raise PermissionError


def _binding(device, credentials, generation, use):
    # No credential or provider content goes into the owner-visible history.
    return digest(json.dumps([device, credentials, generation, use.get('aws_grant_id'),
                              use['operation'], use['fields']]))


def prepare_account_request(registry, credentials, *, account_id, agent_id, grant_id, **use):
    """A pending history entry is not admission. Do not load provider credentials yet."""
    operation, fields = use['operation'], use['fields']
    if (not account_id or operation not in ('headers', 'body', 'calendar') or not fields
            or not set(fields) <= READ_FIELDS):
        raise PermissionError
    database = registry.database
    with sessions.scoped(database, credentials, account_id, agent_id) as (tx, device):
        try:
            _account_use(registry, tx, device, grant_id, credentials=credentials, **use)
            binding = _binding(device, credentials, grant_id, use)
        except PermissionError:
            binding = None
        key, = tx.connection.execute('''
            INSERT INTO access_history (requested_at,operation,fields,outcome,admission) VALUES (%s,%s,%s,%s,%s)
            RETURNING request_id
        ''', (now(), operation, list(fields), 'pending' if binding else 'blocked', binding)).fetchone()
    if not binding:
        raise PermissionError
    return key


def account_request(registry, credentials, *, account_id, agent_id, grant_id, send, pending=None, **use):
    """Immediately before IO, consume the exact prepared read once under the withdrawal lock."""
    database = registry.database
    fields = use['fields'] = tuple(use['fields'])
    key = pending if pending is not None else prepare_account_request(
        registry, credentials, account_id=account_id, agent_id=agent_id, grant_id=grant_id, **use)
    with sessions.scoped(database, credentials, account_id, agent_id) as (tx, device):
        if not tx.connection.execute('''
            UPDATE access_history SET admission = NULL
            WHERE request_id = %s AND admission = %s AND outcome = 'pending'
        ''', (key, _binding(device, credentials, grant_id, use))).rowcount:
            raise PermissionError
        try:
            _account_use(registry, tx, device, grant_id, credentials=credentials, **use)
            sealed, = tx.connection.execute('SELECT sealed FROM access_grant WHERE grant_id = %s',
                                            (grant_id,)).fetchone()
            credential = registry.google.vault.decrypt(sealed).decode() if registry.google.vault and sealed else None
        except (PermissionError, InvalidToken):
            credential = None
        if not credential:
            tx.connection.execute("UPDATE access_history SET outcome = 'blocked' WHERE request_id = %s", (key,))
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
            _account_use(registry, check, device, grant_id, credentials=credentials, **use)
            return result
    return None
