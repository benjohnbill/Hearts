from unittest import TestCase

from tests.K04.fixture import Client, fixture, route


END = '2027-01-11T10:30:00+09:00'
MODEL = 'global.openai.gpt-6.1-terra'


def destination_permissions():
    with fixture() as (registry, client):
        identity = client.login('device-privacy')
        device = identity['device_session']
        policies = registry.policies
        path = '/v1/access/grants'
        data = dict(operation='collect', source_ref='selected', agent_id='career', purpose='compare',
                    data_type='file', fields=['content'], valid_until=END)
        collected = client.call(path, data)
        key = (identity['owner_id'], None, 'selected')
        source = {key: ['content', 'file_name', 'summary', 'extract', 'transcript']}
        arrivals = []

        def deliver(grant, **use):
            terms = grant['grant']
            args = dict(operation=grant['operation'], purpose='compare', data_type='file', source_ref='selected',
                        destination=terms['destination'], channel=terms['channel'], recipient=terms['audience'],
                        fields=terms['allowed_fields'], resource_fields=source)
            values = (client.credential,)
            with policies['authenticated'](values, **route(grant)) as (tx, resolved):
                policies['authority'](tx, resolved, grant['grant_id'], credentials=values, **(args | use))
            arrivals.append((grant['operation'], terms['destination'], tuple(terms['allowed_fields'])))

        deliver(collected)
        base = dict(route(collected), purpose='compare', fields=['content'], valid_until=END)
        local = client.call(path, dict(base, operation='device', recipient=device, channel='local'))
        deliver(local)
        other = Client(client.port, client.provider)
        other.login('device-privacy')
        with TestCase().assertRaises(PermissionError), policies['authenticated']((other.credential,), **route(local)):
            raise AssertionError('local grant authorized another device')
        for operation in ['aws', 'model', 'share']:
            for field in ['content', 'file_name', 'summary', 'transcript', 'extract']:
                with TestCase().assertRaises(PermissionError):
                    deliver(local, operation=operation, destination=operation, fields=[field])
        cloud = client.call(path, dict(base, operation='aws', recipient='hearts', channel='internal',
                                       fields=['content', 'summary']))
        deliver(cloud, fields=['summary'])
        for mismatch in [dict(recipient='other'), dict(purpose='research'), dict(source_ref='other'),
                         dict(data_type='screen'), dict(fields=['file_name']), dict(channel='chat'),
                         dict(resource_fields={key: ['summary']})]:
            with TestCase().assertRaises(PermissionError):
                deliver(cloud, **mismatch)
        model = dict(base, operation='model', recipient=MODEL, channel='bedrock')
        client.call(path, model, expected=403)
        client.call(path, dict(model, off_korea=True, recipient='other'), expected=403)
        model_grant = client.call(path, dict(model, off_korea=True))
        assert model_grant['off_korea'] is True and 'outside Korea' in client.call('/v1/access/settings')['model_notice']
        with TestCase().assertRaises(PermissionError):
            deliver(model_grant)  # Absence of retention/deletion eligibility is not authority.
        model_use = dict(model, off_korea=True, fields=['summary'])
        client.call(path, model_use, expected=403)
        share = client.call(path, dict(base, operation='share', recipient='recipient', channel='chat'))
        with TestCase().assertRaises(PermissionError):
            deliver(share, recipient='other')
        deliver(share)
        client.revoke(collected)
        for old in [collected, local, cloud, model_grant, share]:
            with TestCase().assertRaises(PermissionError):
                deliver(old)
        assert [op for op, *_ in arrivals] == ['collect', 'device', 'aws', 'share']
