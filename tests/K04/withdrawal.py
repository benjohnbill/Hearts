from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import TestCase

from server.gates import Ref, require
from tests.K04.fixture import Client, fixture, route, schedule


def withdrawal_order():
    with fixture() as (registry, client), ThreadPoolExecutor(1) as pool:
        client.login('racing')
        phone = Client(client.port, client.provider)
        device = phone.login('racing')['device_session']
        values = (phone.credential,)
        first, second = client.connect()['grants']
        policies = registry.policies
        resource = schedule(registry, client, first, 'race-first')
        origin, envelope = policies['progress'](device, 'race-first', 'read')
        started = Event()

        def revoke():
            started.set()
            client.revoke(first)

        # A read that already holds the authority lock completes before withdrawal.
        with registry.database.transaction(origin) as tx:
            assert policies['progress_at_use'](tx, device, 'race-first', 'read', envelope, credentials=values)
            future = pool.submit(revoke)
            assert started.wait(2)
            with TestCase().assertRaises(TimeoutError):
                future.result(.15)
            assert tx.progress('race-first', 'read', envelope)[0]['checkpoint'] == 'held'
        future.result(5)
        phone.call(resource, expected=403)

        # Opposite order: a previously resolved read waits and rechecks after commit.
        schedule(registry, client, second, 'race-second')
        origin, stale = policies['progress'](device, 'race-second', 'read')
        started.clear()

        def pending():
            with registry.database.transaction(origin) as tx:
                started.set()
                policies['progress_at_use'](tx, device, 'race-second', 'read', stale, credentials=values)

        with policies['authenticated']((client.credential,), withdrawing_session=True) as (tx, actor):
            policies['revoke_device'](tx, actor, device, credentials=(client.credential,))
            future = pool.submit(pending)
            assert started.wait(2)
            with TestCase().assertRaises(TimeoutError):
                future.result(.15)
        with TestCase().assertRaises(PermissionError):
            future.result(5)
        with registry.database.transaction(origin) as tx:
            with TestCase().assertRaises(PermissionError):
                require(tx, Ref('session', device))
        with policies['authenticated']((client.credential,), **route(second)) as (tx, current):
            assert current == client.identity['device_session'] and tx.scope == origin


def read_start_order():
    with fixture() as (registry, client), ThreadPoolExecutor(1) as pool:
        owner = client.login('transport')['owner_id']
        device = Client(client.port, client.provider)
        device.login('transport')
        credentials = (client.credential,)
        mail, calendar = client.connect()['grants']
        read = dict(route(mail), operation='headers', purpose='compare', channel='oauth', data_type='mail',
                    destination='google', recipient='career', source_ref='mail-2', fields=['headers.subject'],
                    aws_grant_id=client.aws(mail, ['headers.subject'])['grant_id'],
                    resource_fields={(owner, mail['account_id'], 'mail-2'): ['headers.subject']})
        policies = registry.policies
        history = '/v1/access/history'
        # The provider registration must bind this operation to the actual peer.
        from functools import partial
        untrusted = partial(client.provider.transport)
        untrusted.endpoints = {'headers': ('127.0.0.1', 1)}
        connector = policies['account_transport']
        policies['account_transport'] = untrusted
        with TestCase().assertRaises(PermissionError):
            policies['account_request'](credentials, **read)
        assert not client.provider.arrivals
        policies['account_transport'] = connector
        pending = policies['prepare_account_request'](credentials, **read)
        admitted, release = Event(), Event()

        def paused():
            admitted.set()
            assert release.wait(5)

        client.provider.before_start = paused
        started = pool.submit(policies['account_request'], credentials, **read, pending=pending)
        assert admitted.wait(5)
        try:
            during_connect = device.call(history)[-1]['outcome']
            device.revoke(mail)
        finally:
            release.set()
        with TestCase().assertRaises(PermissionError):
            started.result(5)
        assert not client.provider.arrivals, 'provider read started after withdrawal committed'
        assert device.call(history)[-1]['outcome'] == 'blocked'
        assert during_connect == 'prepared', during_connect

        # Force the remaining order: the final admission owns the gate until
        # first write. The receiver withholds its reply until withdrawal commits.
        encoding, proceed, arrived, reply = Event(), Event(), Event(), Event()
        client.provider.before_start = None

        def at_start():
            encoding.set()
            assert proceed.wait(5)

        def wait_for_revoke():
            arrived.set()
            assert reply.wait(5)

        client.provider.at_start = at_start
        client.provider.after_arrival = wait_for_revoke
        read = dict(read, **route(calendar), operation='calendar', data_type='calendar', fields=['start'],
                    source_ref='cal-42', resource_fields={(owner, calendar['account_id'], 'cal-42'): ['start']},
                    aws_grant_id=client.aws(calendar, ['start'])['grant_id'])
        losing = pool.submit(policies['account_request'], credentials, **read)
        assert encoding.wait(5)
        with ThreadPoolExecutor(1) as other:
            withdrawing = other.submit(device.revoke, calendar)
            try:
                with TestCase().assertRaises(TimeoutError):
                    withdrawing.result(.15)
                proceed.set()
                assert arrived.wait(5)
                withdrawing.result(5)
            finally:
                proceed.set()
                reply.set()
        with TestCase().assertRaises(PermissionError):
            losing.result(5)
        assert client.provider.arrivals == [('personal', 'cal-42', ('start',))]


def stale_read_history():
    with fixture() as (registry, client):
        owner = client.login('history')['owner_id']
        second = Client(client.port, client.provider)
        second.login('history')
        mail = client.connect()['grants'][0]
        read = dict(route(mail), operation='headers', purpose='compare', channel='oauth', data_type='mail',
                    destination='google', recipient='career', source_ref='mail-2', fields=['headers.subject'],
                    aws_grant_id=client.aws(mail, ['headers.subject'])['grant_id'],
                    resource_fields={(owner, mail['account_id'], 'mail-2'): ['headers.subject']})
        policies = registry.policies
        history = '/v1/access/history'
        for operation in ('rotate', 'revoke'):
            values = (client.credential,)
            key = policies['prepare_account_request'](values, **read)
            before = second.call(history)[-1]
            if operation == 'rotate':
                client.call('/v1/access/session', {'operation': 'rotate'})
            else:
                second.call('/v1/access/session', {'operation': 'revoke', 'device_session': client.identity['device_session']})
            with TestCase().assertRaises(PermissionError):
                policies['account_request'](values, **read, pending=key)
            assert not client.provider.arrivals
            after = second.call(history)[-1]
            assert after['request_id'] == key and after['outcome'] == 'blocked', after['outcome']
            assert before['request_id'] == key and before['outcome'] == 'prepared'


def read_admission():
    with fixture() as (registry, client):
        owner = client.login('admissions')['owner_id']
        policies = registry.policies
        values = (client.credential,)
        mail, calendar = client.connect()['grants']
        rights = {(owner, mail['account_id'], 'mail-2'): ['headers.subject']}
        read = dict(route(mail), operation='headers', purpose='compare', channel='oauth', data_type='mail',
                    destination='google', recipient='career', source_ref='mail-2',
                    fields=['headers.subject'], resource_fields=rights)
        history = '/v1/access/history'
        with TestCase().assertRaises(PermissionError):
            policies['account_request'](values, **read)
        read['aws_grant_id'] = client.aws(mail, ['headers.subject'])['grant_id']
        pending = policies['prepare_account_request'](values, **read)
        assert client.call(history)[-1]['outcome'] == 'prepared'
        assert not client.provider.arrivals
        client.revoke(mail)
        with TestCase().assertRaises(PermissionError):
            policies['account_request'](values, **read, pending=pending)
        assert not client.provider.arrivals
        assert client.call(history)[-1]['outcome'] == 'blocked'
        allowed = dict(read, **route(calendar), data_type='calendar', operation='calendar', source_ref='cal-42',
                       fields=['start'], resource_fields={(owner, calendar['account_id'], 'cal-42'): ['start']})
        cloud = client.aws(calendar, ['start'])
        allowed['aws_grant_id'] = cloud['grant_id']
        stale = policies['prepare_account_request'](values, **allowed)
        client.revoke(cloud)
        with TestCase().assertRaises(PermissionError):
            policies['account_request'](values, **allowed, pending=stale)
        assert not client.provider.arrivals
        allowed['aws_grant_id'] = client.aws(calendar, ['start'])['grant_id']
        ready = policies['prepare_account_request'](values, **allowed)
        assert policies['account_request'](values, **allowed, pending=ready) == {'marker': 'personal'}
        with TestCase().assertRaises(PermissionError):
            policies['account_request'](values, **allowed, pending=ready)
        assert len(client.provider.arrivals) == 1


def late_response_and_disconnect():
    with fixture() as (registry, client):
        owner = client.login('disconnect')['owner_id']
        personal = client.connect()['grants']
        work, calendar = client.connect('work')['grants']
        team = client.connect('work', 'team')['grants'][0]
        body, = client.extend(work, 'body', 'work')['grants']
        policies = registry.policies
        values = (client.credential,)
        settings = '/v1/access/settings'

        def late():
            assert client.call('/v1/access/history')[-1]['outcome'] == 'pending'
            client.revoke(body)

        client.provider.after_arrival = late

        cloud = client.aws(body, ['body'])
        with TestCase().assertRaises(PermissionError):
            policies['account_request'](values, **route(body), operation='body', purpose='compare', channel='oauth',
                                        aws_grant_id=cloud['grant_id'],
                                        destination='google', recipient='career', data_type='mail', fields=['body'],
                                        source_ref='mail-2',
                                        resource_fields={(owner, body['account_id'], 'mail-2'): ['body']})
        assert len(client.provider.arrivals) == 1
        assert client.call('/v1/access/history')[-1]['outcome'] == 'succeeded'
        shown = client.call(settings)['grants']
        affected = [grant['grant_id'] for grant in shown if grant['account_id'] == work['account_id']]
        params = dict(account_id=work['account_id'], grant_ids=affected)
        client.call('/v1/access/disconnect', dict(params, grant_ids=affected[:1]), expected=403)
        result = client.call('/v1/access/disconnect', params)
        assert result['provider_cancellation'] == 'unconfirmed' and result['cleanup'] == 'pending'
        assert client.call(settings)['grants'] == personal
        for grant in (work, calendar, team, body):
            with TestCase().assertRaises(PermissionError), policies['authenticated'](values, **route(grant)):
                raise AssertionError('disconnected grant admitted')
        new = client.connect('work')['grants'][0]
        assert new['grant_id'] != work['grant_id']
        with TestCase().assertRaises(PermissionError), policies['authenticated'](values, **route(work)):
            raise AssertionError('old grant admitted after reconnect')
