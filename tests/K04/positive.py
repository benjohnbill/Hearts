from tests.K03.fixture import cluster, compose


def sign_in():
    from tests.K04.fixture import fixture
    with fixture() as (registry, client):
        info = client.login()
        assert info['device_session'] != client.credential
        assert registry.policies['session'](client.credential) == info['device_session']
        assert client.call('/v1/access/settings')['grants'] == []


def separate_google_grants():
    from tests.K04.fixture import fixture
    with fixture() as (_, client):
        client.login('oauth-owner')
        connected = client.connect()
        headers, calendar = connected['grants']
        assert [headers['operation'], calendar['operation']] == ['headers', 'calendar']
        assert headers['grant']['allowed_fields'] == ['headers']
        assert headers['account_id'] != client.identity['owner_id']
        client.extend(headers, 'body', subject='work', expected=403)
        client.provider.scopes = 'openid'
        denied = client.extend(calendar, 'write')
        assert denied['grants'] == [] and denied['direct_edit']
        client.provider.scopes = None
        body, = client.extend(headers, 'body')['grants']
        assert body['grant']['allowed_fields'] == ['body']
        assert len(client.call('/v1/access/settings')['grants']) == 3
        write, = client.extend(calendar, 'write')['grants']
        assert write['operation'] == 'write' and write['source_ref'] == 'cal-42'
        client.provider.scopes = 'openid https://www.googleapis.com/auth/gmail.metadata'
        partial, = client.connect('other')['grants']
        assert partial['operation'] == 'headers' and partial['account_id'] != headers['account_id']


def supplied_item_without_account():
    from tests.K04.fixture import fixture, route
    with fixture() as (_, client):
        client.login('no-account')
        client.provider.scopes = 'openid'
        assert client.connect()['grants'] == []
        preferences = dict(time_zone='Asia/Seoul', quiet_from='23:15', quiet_until='07:45')
        path = '/v1/access/settings'
        client.call(path, preferences)
        settings = client.call(path)
        assert all(settings[name] == value for name, value in preferences.items())
        client.call(path, dict(preferences, time_zone='Unknown/Zone'), expected=403)
        client.call(path, dict(preferences, quiet_from='25:61'), expected=403)
        params = dict(agent_id='career', purpose='compare', item='synthetic marker',
                      allow_aws=True, valid_until='2027-01-11T12:00:00+09:00')
        client.call('/v1/access/items', dict(params, allow_aws=False), expected=403)
        grant = client.call('/v1/access/items', params)
        assert grant['account_id'] is None and grant['operation'] == 'supplied'
        assert 'synthetic marker' not in str(client.call(path))
        read = '/v1/access/items/read'
        assert client.call(read, route(grant))['item'] == params['item']
        client.call(read, dict(route(grant), agent_id='team'), expected=403)
        client.call(read, dict(route(grant), account_id='work'), expected=403)
        client.revoke(grant)
        client.call(read, route(grant), expected=403)
        assert client.call('/v1/access/history') == []


def actual_request_history():
    from unittest import TestCase
    from tests.K04.fixture import fixture, route
    with fixture() as (registry, client):
        owner = client.login('history-owner')['owner_id']
        personal = client.connect()['grants'][0]
        work = client.connect('work')['grants'][0]
        body, = client.extend(personal, 'body')['grants']
        allowed = {(owner, personal['account_id'], 'mail-2'): ['headers.subject', 'body'],
                   (owner, work['account_id'], 'mail-2'): ['headers.subject']}
        aws = {}
        for origin in [personal, work, body]:
            fields = ['body'] if origin == body else ['headers.subject']
            aws[origin['grant_id']] = client.aws(origin, fields)['grant_id']

        def read(grant, **overrides):
            fields = ['body'] if grant == body else ['headers.subject']
            params = dict(route(grant), purpose='compare', operation=grant['operation'], fields=fields,
                          aws_grant_id=aws[grant['grant_id']],
                          source_ref='mail-2', recipient='career', resource_fields=allowed,
                          channel='oauth', destination='google', data_type='mail')
            return registry.policies['account_request']((client.credential,), send=client.provider.read,
                                                       **(params | overrides))

        assert read(personal) == {'marker': 'personal'}
        assert read(work) == {'marker': 'work'}
        assert read(body) == {'marker': 'personal'}
        for outcome in ['failed', 'pending']:
            client.provider.outcome = outcome
            assert read(body) is None
        history = client.call('/v1/access/history')
        assert [(h['operation'], h['outcome']) for h in history] == [
            ('headers', 'succeeded'), ('headers', 'succeeded'), ('body', 'succeeded'),
            ('body', 'failed'), ('body', 'pending')]
        assert all(row['agent_id'] == 'career' and row['requested_at'] for row in history)
        with TestCase().assertRaises(PermissionError):
            read(personal, account_id=work['account_id'])
        for denied in [None, aws[work['grant_id']], aws[body['grant_id']]]:
            with TestCase().assertRaises(PermissionError):
                read(personal, aws_grant_id=denied)
        for delta in [dict(agent_id='team'), dict(purpose='publish'), dict(fields=['body']),
                      dict(fields=['headers.author_zone']), dict(fields=['headers']), dict(resource_fields={}),
                      dict(destination='aws'), dict(source_ref='mail-3'), dict(recipient='team')]:
            with TestCase().assertRaises(PermissionError):
                read(personal, **delta)
        client.revoke(body)
        with TestCase().assertRaises(PermissionError):
            read(body)
        history = client.call('/v1/access/history')
        assert history[-1]['outcome'] == 'blocked'
        assert len(client.provider.arrivals) == 5
        assert [row[0] for row in client.provider.arrivals] == ['personal', 'work', 'personal', 'personal', 'personal']
        assert not any(value in str(history) for value in (*client.provider.issued, client.credential, 'marker'))


def scoped_cost():
    from urllib.parse import urlencode
    from tests.K04.fixture import fixture, route
    with fixture() as (_, client):
        client.login('allowance')
        grant = client.connect()['grants'][0]
        path = '/v1/cost?' + urlencode(route(grant))
        assert client.call(path)['funding'] == 'unknown'
        first = client.credential
        client.call('/v1/access/session', {'operation': 'rotate'})
        client.call(path, headers=[('X-Device-Session', first)], expected=403)
        assert client.call(path)['affected_steps'] == []
        client.revoke(grant)
        client.call(path, expected=403)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        from tests.K04.fixture import run
        from tests.K04.handoffs import scoped_sources
        run(sign_in, separate_google_grants, supplied_item_without_account, actual_request_history,
            scoped_sources, scoped_cost)
    else:
        from tests.K10.upgrade import prior_database
        with cluster():
            compose('run', '--rm', '-T', 'worker', 'python', '-m', 'tests.K04.positive', 'inside')
            prior_database()
            compose('run', '--rm', '-T', 'migrate', 'python', '-m', 'tests.K04.upgrade')
