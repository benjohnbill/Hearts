"""Real HTTP sessions and consent, PostgreSQL state, controlled time and synthetic sources."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
import os
import sys
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from contracts import core
from server import cost, gates
from server.access.sessions import sign_in
from server.approval import store
from server.control.store import authorized
from server.delegation.intent import operation
from server.evidence.store import Notice
from server.responses.current import Stale
from server.state import now
from tests.C02.fixture import EVENT, clock, connected, start
from tests.C02.scenarios import forget_mail
from tests.C05.scenarios import accept
from tests.C06.contract import check
from tests.K04.fixture import Client
from tests.receiver.client_api import ClientAPI


def view(client, path, write, **options):
    data = dict(write_grant_id=write['grant_id'])
    result = client.call(path + '/preview', data, **options)
    if options.get('expected', 200) == 200:
        check(path + '/preview', data, result)
    return result


def decide(preview, mode='approve'):
    return dict(preview, decision=mode, responded_at=now().isoformat())


def competing(registry, client, path, card, write):
    device, credential = sign_in(registry.database, card['owner_id'], now() + timedelta(hours=1))
    other = dict(headers=[('X-Device-Session', credential)], origin=None)
    a, b = view(client, path, write), view(client, path, write, **other)
    assert a['displayed']['device_session'] != b['displayed']['device_session'] == device
    barrier = Barrier(2)

    def send(args):
        preview, options = args
        barrier.wait(5)
        try:
            return client.call(path, decide(preview), **options)
        except AssertionError as problem:
            assert problem.args == ((path, 409, 200),)
            return None

    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(send, [(a, {}), (b, other)]))
    result, = [row for row in both if row]
    for opts, ticket in (({}, a), (other, b)):
        current = client.call(path, **opts)
        assert current == dict(result, device_session=ticket['displayed']['device_session'])
    return result


def verify(registry, client, card, path, write, value):
    core.validate('H06', value)
    task, step = value['task_id'], value['step_id']
    body = client.call('/v1/tasks/' + task + '/plan')
    move, = [s for s in body['steps'] if s['step_id'] == step]
    assert all(value[k] == move[k] for k in ('operation_key', 'operation_revision', 'intent'))
    assert value['proposal_revision'] == card['proposal_revision'] and value['proposal_id'] == card['proposal_id']
    assert value['evidence'] == card['evidence'] and value['change'] == card['change']
    assert value['change']['after'] == dict(start=start(16), end=start(17))
    expected = dict(write['grant'], purpose='change', audience=card['owner_id'], channel='app',
                    destination='control', allowed_fields=['start', 'end', 'time_zone'])
    assert value['grant'] == expected
    client.call('/v1/proposals/' + card['proposal_id'], expected=409)
    assert value['approver_id'] == card['owner_id'] and value['scope'] == 'displayed_change'
    creds = (client.credential,)
    with authorized(registry, creds, task) as (_, device, scopes, select):
        tx = select(*scopes[0])
        resolve = registry.policies['current_approval']
        with TestCase().assertRaises(Stale):
            resolve(tx, device, creds, task, step, approval_id='copied')
        permitted = resolve(tx, device, creds, task, step, approval_id=value['approval_id'])
        assert permitted.approval == value and permitted.write_grant_id == write['grant_id']
        call = cost.for_change(permitted.plan, permitted.approval, attempt_id='check', bounded=True, simulated=True)
        assert call.maximum_cents == 0 and call.use_by == datetime.fromisoformat(value['expires_at'])
        assert tx.connection.execute('SELECT task_id FROM delegated_task').fetchall() == [(task,)]
        assert tx.connection.execute('SELECT task_id FROM action_approval').fetchall() == [(task,)]
        assert not tx.connection.execute("SELECT 1 FROM prevention.record WHERE kind='send'").fetchone()
    authority = {k: card[k] for k in ('owner_id', 'requester_id', 'agent_id', 'roles')}
    authority.update(device_sessions=[device, value['device_session']], accounts=[write['account_id']],
                     grants=[card['grant'], expected])
    receiver = ClientAPI(now(), authority)
    receiver.publish(card)
    receiver.publish(value)
    assert receiver.receive('GET', path, device, None) == (200, client.call(path))


def altered(client, path, decision):
    praise = dict(decision, decision='좋네')
    check(path, praise, client.call(path, praise, expected=422), rejected=True)
    client.call(path, dict(decision, responded_at=(now() + timedelta(seconds=1)).isoformat()), expected=409)
    client.call(path, decision, origin=None, expected=403)
    for field, value in [('before', {}), ('after', dict(start=start(17))), ('time_zone', 'UTC'),
                         ('recipients', ['other']), ('effects', []), ('target', 'other'),
                         ('account_id', 'other'), ('target_revision', 8), ('reversible', 1),
                         ('cost', dict(unit='KRW', amount=False))]:
        changed = deepcopy(decision)
        changed['displayed']['change'][field] = value
        client.call(path, changed, expected=409)
    for field in ('grant', 'write_grant_id', 'operation_key', 'operation_revision', 'evidence',
                  'proposal_revision', 'agent_id', 'device_session'):
        changed = deepcopy(decision)
        changed['displayed'][field] = 'other'
        client.call(path, changed, expected=409)


def run(name, endpoint):
    with connected(endpoint) as (registry, client, grants, _, request):
        creds = (client.credential,)
        clock('11:00' if name == 'earlier' else '10:50')
        apply = registry.policies['apply_observation']
        refresh = registry.policies['calendar_evidence'].refresh
        event, notice = refresh(creds, request).observations
        apply(creds, notice, grant_id=request.mail[0], notice=Notice(EVENT, 'organizer'))
        apply(creds, event, grant_id=request.calendar)
        card = registry.policies['calendar_decision'].decide(creds, request)
        proposal = '/v1/proposals/' + card['proposal_id']
        direct = proposal + '/direct'
        submit = proposal + '/responses'
        calendar = grants['calendar']
        collection = dict(calendar, grant_id=calendar['parent_id'])
        assert client.call(proposal) == card
        auth = dict(account_id=request.account_id, agent_id=request.agent_id, grant_id=request.calendar)
        with registry.policies['authenticated'](creds, **auth) as (tx, _):
            scope = tx.scope
        view(client, direct, collection, expected=403)
        if name == 'receipt':
            decision = dict(accept(card, 'approve'), response='approve', scope='displayed_change')
            assert client.call(submit, decision)['outcome'] == 'received'
            write, = client.extend(collection, 'write')['grants']
            view(client, direct, write, expected=409)
            with registry.database.transaction(scope) as tx:
                assert not tx.connection.execute('SELECT 1 FROM delegated_task').fetchone()
                assert not tx.connection.execute('SELECT 1 FROM action_approval').fetchone()
            return
        write, = client.extend(collection, 'write')['grants']
        if name == 'rollback':
            choice = decide(view(client, direct, write), 'direct')
            with patch.object(registry.google, 'vault', None):
                view(client, direct, write, expected=403)
                client.call(direct, choice, expected=403)
            altered(client, direct, choice)
            with patch.object(store, 'record', side_effect=Stale):
                client.call(direct, choice, expected=409)
            with registry.database.transaction(scope) as tx:
                for table in ('delegated_task', 'prevention.proposal_response', 'prevention.approval_head',
                              'prevention.intended_effect', 'action_approval', 'step_state'):
                    assert not tx.connection.execute('SELECT 1 FROM ' + table).fetchone()
            assert client.call(proposal) == card
            client.call(submit, dict(accept(card, 'edit'), response='edit', scope='displayed_change',
                                     correction=dict(end=start(18))))
            client.call(direct, choice, expected=409)
            return
        if name == 'direct':
            preview = view(client, direct, write)
            decision = decide(preview, 'direct')
            clock('10:51')
            value = client.call(direct, decision)
            check(direct, decision, value)
            assert client.call(direct, decision) == value
            assert datetime.fromisoformat(value['approved_at']) == datetime.fromisoformat(decision['responded_at'])
            task = value['task_id']
        else:
            task = client.call(submit, accept(card, 'delegate'))['task_id']
        api = '/v1/tasks/' + task
        path = api + '/steps/move/approval'
        if name != 'direct':
            client.call(path, expected=404)
            decision = decide(view(client, path, write))
            if name == 'tamper':
                altered(client, path, decision)
                client.call(path, dict(decision, decision='direct'), expected=422)
                client.call(path.replace('move', 'verify'), decision, expected=404)
                view(client, path, calendar, expected=403)
                uri = client.start(operation='write', account_id=request.account_id, agent_id=request.agent_id,
                                   grant_id=collection['grant_id'], fields=['start'])
                limited, = client.call('/v1/access/complete', client.provider.code(uri, 'personal'))['grants']
                view(client, path, limited, expected=403)
                outsider = Client(client.port, client.provider)
                outsider.login('other')
                outsider.call(path, decision, expected=403)
                outsider.call(path, expected=403)
                client.call(path, expected=404)
            if name == 'race':
                value = competing(registry, client, path, card, write)
            else:
                value = client.call(path, decision)
                check(path, decision, value)
                assert client.call(path, decision) == value
        verify(registry, client, card, path, write, value)
        if name == 'tamper':
            with patch.object(registry.google, 'vault', None):
                view(client, path, write, expected=403)
                client.call(path, decision, expected=403)
                client.call(path, expected=403)
            clock('10:51')
            client.call(path, dict(decision, responded_at=now().isoformat()), expected=409)
            assert client.call(path) == value
        if name == 'withdraw':
            client.revoke(write)
            client.call(path, expected=403)
            client.call(path, decision, expected=403)
            new, = client.extend(collection, 'write')['grants']
            client.call(path, expected=403)
            assert client.call(path, decide(view(client, path, new)))['approval_id'] != value['approval_id']
            client.revoke(grants['body'])
            client.call(path, expected=403)
        if name == 'forget':
            forget_mail(registry, creds, request)
            client.call(path, expected=409)
        if name == 'session':
            device, credential = sign_in(registry.database, card['owner_id'], now() + timedelta(hours=1))
            opts = dict(headers=[('X-Device-Session', credential)], origin=None)
            assert client.call(path, **opts)['device_session'] == device
            client.call('/v1/access/session', dict(operation='revoke', device_session=card['device_session']), **opts)
            client.call(path, expected=403, **opts)
        if name == 'stop':
            client.call(api + '/stop', client.call(api)['stop_request'])
            client.call(path, expected=403)
        if name in ('revision', 'cancel', 'missed'):
            with registry.database.transaction(scope) as tx:
                if name == 'revision':
                    change = dict(card['change'], after=dict(start=start(16), end=start(18)))
                    operation(tx, card['opportunity_id'], ['calendar.change', EVENT], change,
                              intent='single_total', replaces=1)
                elif name == 'cancel':
                    gates.cancel(tx, value['operation_key'])
                else:
                    tx.connection.execute('''INSERT INTO prevention.missed_change
                        (operation_key,approval_id,missed_at) VALUES (%s,%s,%s)''',
                        (value['operation_key'], value['approval_id'], now()))
            client.call(path, expected=403 if name == 'cancel' else 409)
        if name == 'target':
            print('approved', flush=True)
            assert input() == 'refresh'
            clock('10:51')
            updated = replace(request, generation=3, refresh_id='changed')
            event, notice = refresh(creds, updated).observations
            assert event['source_revision'] != value['change']['target_revision']
            apply(creds, notice, grant_id=request.mail[0], notice=Notice(EVENT, 'organizer'))
            apply(creds, event, grant_id=request.calendar)
            client.call(path, expected=409)
            client.call(path, decision, expected=409)
        if name == 'approve':
            os.environ['HEARTS_NOW'] = '2027-01-11T10:59:59+09:00'
            assert client.call(path, decision) == client.call(path) == value
            clock('11:00')
            assert datetime.fromisoformat(value['expires_at']) == now()
            client.call(path, expected=409)
            client.call(path, decision, expected=409)
            renewed = client.call(path, decide(view(client, path, write)))
            assert renewed['approval_id'] != value['approval_id'] and client.call(path) == renewed
        if name == 'earlier':
            clock('11:09')
            assert datetime.fromisoformat(value['expires_at']) == now()
            client.call(path, expected=403)
        if name == 'refresh':
            newer = replace(request, generation=3, refresh_id='again')
            event, notice = refresh(creds, newer).observations
            apply(creds, notice, grant_id=request.mail[0], notice=Notice(EVENT, 'organizer'))
            client.call(path, expected=409)
            apply(creds, event, grant_id=request.calendar)
            assert client.call(path) == value


if __name__ == '__main__':
    run(*sys.argv[1:])
