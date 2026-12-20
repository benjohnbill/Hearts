"""Registered policies. Resource permissions come from the trusted source adapter, never HTTP claims."""
import json
from io import BufferedReader

from cryptography.fernet import InvalidToken

from server.access import grants, sessions
from server.access.directory import require_recipient
from server.access.google import digest
from server.access.transport import AccountTransport, ReplyStream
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
    """A prepared history entry is not admission. Do not load provider credentials yet."""
    operation, fields = use['operation'], tuple(use['fields'])
    credentials = tuple(credentials)
    use['fields'] = fields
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
        ''', (now(), operation, list(fields), 'prepared' if binding else 'blocked', binding)).fetchone()
    if not binding:
        raise PermissionError
    return key


def account_request(registry, credentials, *, account_id, agent_id, grant_id, pending=None, **use):
    """Consume intent durably before any IO, then serialize first write with withdrawal."""
    database = registry.database
    credentials = tuple(credentials)
    fields = use['fields'] = tuple(use['fields'])
    key = pending if pending is not None else prepare_account_request(
        registry, credentials, account_id=account_id, agent_id=agent_id, grant_id=grant_id, **use)
    scope, device = sessions.identify(database, credentials, account_id, agent_id)
    connect = registry.policies.get('account_transport')
    endpoint = getattr(connect, 'endpoints', {}).get(use['operation'])
    with database.transaction(scope) as tx:
        require(tx)
        # Retire the exact intent before any possible crash at the first write.
        # A revoked credential can only retire its own digest-bound preparation.
        if not tx.connection.execute('''
            UPDATE access_history SET admission = NULL
            WHERE request_id = %s AND admission = %s AND outcome = 'prepared'
        ''', (key, _binding(device, credentials, grant_id, use))).rowcount:
            raise PermissionError
        try:
            _account_use(registry, tx, device, grant_id, credentials=credentials, **use)
        except PermissionError:
            connect = None
        if not connect or not endpoint:
            _outcome(tx, key, 'blocked')
    if not connect or not endpoint:
        raise PermissionError

    attempted = False
    try:
        with connect(operation=use['operation'], account_id=account_id, agent_id=agent_id) as transport:
            # A process can disappear between the first write and its commit. Once
            # the socket is ready, fail towards an uncertain outcome, never replay.
            with database.transaction(scope) as intent:
                require(intent)
                _outcome(intent, key, 'unknown')
            with database.transaction(scope) as tx:
                _account_use(registry, tx, device, grant_id, credentials=credentials, **use)
                sealed, = tx.connection.execute('SELECT sealed FROM access_grant WHERE grant_id = %s',
                                                (grant_id,)).fetchone()
                if type(transport) is not AccountTransport or not registry.google.vault or not sealed:
                    raise PermissionError
                if (connect is not registry.policies.get('account_transport')
                        or endpoint != connect.endpoints.get(use['operation'])):
                    raise PermissionError
                transport.verify(endpoint)
                # Only the trusted pure encoder sees these values, never the caller or transport factory.
                request = transport.encode(registry.google.vault.decrypt(sealed).decode(), use['source_ref'], fields)
                if type(request) is not bytes or not 0 < len(request) <= 65536:
                    raise PermissionError
                # The withdrawal lock freezes membership, not time. Encoding may
                # have outlived the session, the collection grant or AWS consent.
                transport.verify(endpoint)
                _account_use(registry, tx, device, grant_id, credentials=credentials, **use)
                attempted = True
                if transport.connection.send(request) != len(request):
                    return None
                del request
                stream = ReplyStream(transport.connection, transport.response_timeout)
                tx.connection.execute('''
                    UPDATE access_history SET outcome = 'pending', reply_deadline = %s WHERE request_id = %s
                ''', (stream.deadline, key))
            with BufferedReader(stream) as reader:
                stream.remaining()
                outcome, result = transport.receive(reader)
                stream.remaining()
    except (OSError, InvalidToken):
        if not attempted:
            with database.transaction(scope) as blocked:
                require(blocked)
                _outcome(blocked, key, 'blocked')
            raise PermissionError from None
        outcome, result = 'unknown', None

    with database.transaction(scope) as finish:
        require(finish)
        _outcome(finish, key, outcome if outcome in ('succeeded', 'failed') else 'unknown')
    if outcome == 'succeeded':
        with database.transaction(scope) as check:
            _account_use(registry, check, device, grant_id, credentials=credentials, **use)
            return result
    return None


def _outcome(tx, key, outcome):
    tx.connection.execute('UPDATE access_history SET outcome = %s WHERE request_id = %s', (outcome, key))
