import json
from unittest import TestCase

from contracts import handoffs
from server.state import now
from tests.K04.fixture import fixture, route


def scoped_sources():
    with fixture() as (registry, client):
        owner = client.login('source-owner')['owner_id']
        start = client.start(operation='connect', agent_id='career', purpose='compare', mail_source='mail-2',
                             calendar_source='demo-calendar/cal-42', header_fields=['headers.author_zone'])
        complete = '/v1/access/complete'
        headers, calendar = client.call(complete, client.provider.code(start, 'personal'))['grants']
        start = client.start(operation='body', **route(headers), fields=['body.start'])
        body, = client.call(complete, client.provider.code(start, 'personal'))['grants']
        assert headers['grant']['allowed_fields'] == ['headers.author_zone']
        assert body['grant']['allowed_fields'] == ['body.start']
        values = (client.credential,)
        policies = registry.policies
        stamp = now().isoformat()
        for entry, fields, data in [
            (headers, ['headers.author_zone'], {'headers': {'author_zone': 'Asia/Seoul'}}),
            (body, ['body.start'], {'body': {'start': stamp}}),
            (calendar, ['attendees', 'attendees_complete'], {'attendees': [], 'attendees_complete': True}),
        ]:
            with policies['authenticated'](values, **route(entry)) as (tx, device):
                key = owner, entry['account_id'], entry['source_ref']
                trusted = policies['authority'](tx, device, entry['grant_id'], credentials=values,
                    source_ref=entry['source_ref'], data_type=entry['data_type'], operation=entry['operation'],
                    purpose='compare', recipient='career', channel='oauth', destination='google', fields=fields,
                    resource_fields={key: fields})
                envelope = dict(owner_id=owner, requester_id=owner, device_session=device, roles=['owner'],
                                agent_id='career', contract_version='1.2.0', required_extensions=['source_fields.v1'],
                                grant=entry['grant'])
                source = dict(owner_id=owner, account_id=entry['account_id'], source_ref=entry['source_ref'],
                              source_revision=2)
                observation = dict(envelope, account_id=source['account_id'], source_ref=source['source_ref'],
                                   source_revision=2, handoff='H01', kind='update', read_id='read',
                                   delivery_id='delivery', occurred_at=stamp, observed_at=stamp, received_at=stamp,
                                   consent_version=entry['grant']['consent_version'], fields_read=list(data),
                                   values=data, coverage='one', gaps=[], correction_evidence=[])
                reply = dict(envelope, handoff='H02', direction='reply', target=source, opportunity_id='opportunity',
                             valid_at=stamp, known_at=stamp, required_read_ids=['read'], applied_read_ids=['read'],
                             claims=[], observed_states=[], evidence_ids=['evidence'], conflicts=[], unknowns=[],
                             valid_until=entry['grant']['valid_until'])
                if entry == calendar:
                    reply['observed_states'].append(dict(source, read_id='read', observed_at=stamp, values=data))
                else:
                    reply['claims'].append(dict(speaker='sender', kind='notice', provenance=source, values=data))
                for kind, record in [('H01', observation), ('H02Reply', reply)]:
                    wire = handoffs.encode(kind, record)
                    received = handoffs.receive(kind, json.loads(wire), session=device, authority=trusted, now=now())
                    assert received == record and client.credential.encode() not in wire
                if entry == headers:
                    observation['values'] = {'headers': {'subject': 'not granted'}}
                    from jsonschema import ValidationError
                    with TestCase().assertRaises(ValidationError):
                        handoffs.receive('H01', observation, session=device, authority=trusted, now=now())
