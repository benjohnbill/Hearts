from datetime import timedelta
from unittest import TestCase

from server.state import now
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
        cloud_choice = dict(base, operation='aws', recipient='hearts', channel='internal', fields=['summary'])
        client.call(path, cloud_choice, expected=403)
        client.call(path, dict(cloud_choice, dependencies={'summary': ['window']}), expected=403)
        lineage = {'summary': ['content']}
        cloud = client.call(path, dict(cloud_choice, dependencies=lineage))
        deliver(cloud, fields=['summary'], dependencies=lineage)
        assert arrivals[-1] == ('aws', 'aws', ('summary',))
        for mismatch in [dict(fields=['content']), dict(dependencies={}),
                         dict(dependencies={'summary': ['window']}), dict(dependencies={'summary': ['content', 'window']})]:
            with TestCase().assertRaises(PermissionError):
                deliver(cloud, **mismatch)
        combined = client.call(path, dict(cloud_choice, fields=['content', 'summary'], dependencies=lineage))
        deliver(combined, fields=['content'])
        deliver(combined, fields=['summary'], dependencies=lineage)
        for mismatch in [dict(recipient='other'), dict(purpose='research'), dict(source_ref='other'),
                         dict(data_type='screen'), dict(fields=['file_name']), dict(channel='chat'),
                         dict(resource_fields={key: ['summary']})]:
            with TestCase().assertRaises(PermissionError):
                deliver(cloud, dependencies=lineage, **mismatch)
        model = dict(base, operation='model', recipient=MODEL, channel='bedrock')
        client.call(path, model, expected=403)
        client.call(path, dict(model, off_korea=True, recipient='other'), expected=403)
        model_grant = client.call(path, dict(model, off_korea=True))
        assert model_grant['off_korea'] is True and 'outside Korea' in client.call('/v1/access/settings')['model_notice']
        with TestCase().assertRaises(PermissionError):
            deliver(model_grant)  # Absence of retention/deletion eligibility is not authority.
        model_use = dict(model, off_korea=True, fields=['summary'])
        client.call(path, model_use, expected=403)
        choice = dict(base, operation='share', recipient='contact-1', channel='chat')
        client.call(path, choice, expected=403)
        choice['destination'] = 'inbox-1'
        client.call(path, choice, expected=403)
        from server.access.directory import Recipient
        contact = Recipient('contact-1', 'chat', 'inbox-1', now(), now() + timedelta(hours=1))
        directory = {(identity['owner_id'], 'contact-1', 'chat'): contact}

        def resolve(tx, recipient_id, channel):
            return directory.get((tx.scope.owner_id, recipient_id, channel))

        policies['resolve_recipient'] = resolve
        for changed in [dict(recipient='display-label'), dict(channel='other'), dict(destination='inbox-2')]:
            client.call(path, choice | changed, expected=403)
        share = client.call(path, choice)
        assert share['grant']['destination'] == 'inbox-1'
        with TestCase().assertRaises(PermissionError):
            deliver(share, recipient='other')
        deliver(share)
        for changed in [None, contact._replace(destination='inbox-2'), contact._replace(recipient_id='contact-2'),
                        contact._replace(channel='other'), contact._replace(valid_until=now())]:
            directory[identity['owner_id'], 'contact-1', 'chat'] = changed
            with TestCase().assertRaises(PermissionError):
                deliver(share)
            client.call(path, choice, expected=403)
        del policies['resolve_recipient']
        with TestCase().assertRaises(PermissionError):
            deliver(share)
        client.revoke(collected)
        for old in [collected, local, cloud, model_grant, share]:
            with TestCase().assertRaises(PermissionError):
                deliver(old)
        assert [op for op, *_ in arrivals] == ['collect', 'device', 'aws', 'aws', 'aws', 'share']
