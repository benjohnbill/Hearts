"""Every generation has one source, one use, and one audience. Never union Grants."""
from datetime import datetime, timedelta
from uuid import uuid4

from psycopg.types.json import Jsonb

from server.access.google import digest
from server.gates import Ref, require
from server.state import now


SCOPES = {key: 'https://www.googleapis.com/auth/' + name for key, name in (
    ('headers', 'gmail.metadata'), ('calendar', 'calendar.events.readonly'),
    ('body', 'gmail.readonly'), ('write', 'calendar.events'))}
FIELDS = {'headers': ['headers'], 'body': ['body'],
          'calendar': ['start', 'end', 'time_zone', 'attendees', 'attendees_complete', 'recurrence'],
          'write': ['start', 'end', 'time_zone']}
DIRECT = 'https://calendar.google.com/calendar/u/0/r'


def store(tx, operation, source, data_type, purpose, fields, until, *, recipient, destination, channel,
          parent=None, provider_scope=None, sealed=None, off_korea=False, dependencies=None):
    if until <= now():
        raise PermissionError
    terms = dict(purpose=purpose, audience=recipient, channel=channel, allowed_fields=fields,
                 destination=destination, valid_from=now().isoformat(), valid_until=until.isoformat())
    generation = str(uuid4())
    require(tx, Ref('revoke', generation))
    tx.connection.execute('INSERT INTO access_route DEFAULT VALUES ON CONFLICT DO NOTHING')
    tx.connection.execute('''
        INSERT INTO access_grant (grant_id,operation,source_ref,data_type,terms,parent_id,provider_scope,sealed,
                                  off_korea,dependencies)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ''', (generation, operation, source, data_type, Jsonb(terms), parent, provider_scope, sealed, off_korea,
          Jsonb(dependencies or {})))
    return current(tx, generation)


def current(tx, generation, *, device=None):
    require(tx, Ref('revoke', generation))
    row = tx.connection.execute('''
        SELECT operation, source_ref, data_type, revision, terms, parent_id, provider_scope, off_korea, dependencies
        FROM access_grant WHERE grant_id = %s AND withdrawn_at IS NULL
    ''', (generation,)).fetchone()
    if not row:
        raise PermissionError
    operation, source, data_type, revision, terms, parent, provider_scope, off_korea, dependencies = row
    require(tx, Ref('delete', source), Ref('unshare', generation))
    if not datetime.fromisoformat(terms['valid_from']) <= now() < datetime.fromisoformat(terms['valid_until']):
        raise PermissionError
    if operation in ('collect', 'device'):
        require(tx, Ref('session', terms['audience']))
        if device is not None and terms['audience'] != device:
            raise PermissionError
    if parent:
        if dependencies is None:
            raise PermissionError
        current(tx, parent, device=device)
    return dict(grant_id=generation, agent_id=tx.scope.agent_id, account_id=tx.scope.account_id,
                source_ref=source, operation=operation, data_type=data_type, parent_id=parent,
                off_korea=off_korea, dependencies=dependencies or {}, provider_scope=provider_scope,
                grant=dict(terms, consent_version=revision))


def all_current(tx):
    require(tx)
    for generation, in tx.connection.execute('''
        SELECT grant_id FROM access_grant WHERE withdrawn_at IS NULL ORDER BY revision
    '''):
        try:
            yield current(tx, generation)
        except PermissionError:
            continue  # Expired or prevented; do not advertise a restored grant.


def scopes(tx, choice):
    operation = choice['operation']
    for category, name in [('headers', 'header_fields'), ('calendar', 'calendar_fields'), (operation, 'fields')]:
        if name not in choice:
            continue
        allowed = set(FIELDS[category])
        if category == 'headers':
            allowed.update(('headers.invite', 'headers.subject', 'headers.author_zone'))
        if category == 'body':
            allowed.update(('body.start', 'body.corrects'))
        selected = choice[name]
        if not selected or len(set(selected)) != len(selected) or not set(selected) <= allowed:
            raise PermissionError
    if operation == 'connect':
        return ['headers', 'calendar']
    parent = current(tx, choice['grant_id'])
    if parent['operation'] != {'body': 'headers', 'write': 'calendar'}[operation]:
        raise PermissionError
    return [operation]


def connected_account(owner, identity):
    return digest('google-account:' + owner + ':' + identity)


def connect(google, tx, choice, data):
    actual = data.get('scope')
    value = data.get('access_token')
    seconds = data.get('expires_in')
    if (not google.vault or not isinstance(actual, str) or not isinstance(value, str) or not value
            or type(seconds) is not int or not 0 < seconds <= 86400):
        raise PermissionError
    operations = scopes(tx, choice)
    grants = []
    for operation in operations:
        if SCOPES[operation] not in actual.split():
            continue
        if 'grant_id' in choice:
            base = current(tx, choice['grant_id'])
            source, purpose = base['source_ref'], base['grant']['purpose']
        else:
            source = choice['mail_source' if operation == 'headers' else 'calendar_source']
            purpose = choice['purpose']
        name = {'headers': 'header_fields', 'calendar': 'calendar_fields'}.get(operation, 'fields')
        grants.append(store(tx, operation, source, 'mail' if operation in ('headers', 'body') else 'calendar',
                            purpose, choice.get(name, FIELDS[operation]), now() + timedelta(seconds=seconds),
                            recipient=tx.scope.agent_id, destination='google', channel='oauth',
                            provider_scope=SCOPES[operation], sealed=google.vault.encrypt(value.encode())))
    return dict(account_id=tx.scope.account_id, grants=grants,
                refused=[op for op in operations if SCOPES[op] not in actual.split()], direct_edit=DIRECT)
