"""Real K04 sessions and PostgreSQL. Only the provider and clock are synthetic."""
import os
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

from tests.K04.fixture import fixture
from server.evidence.store import Notice
from server.state import now


EVENT = 'demo-calendar/cal-42'
NOTICE = Notice(EVENT, 'organizer')


def t(minute):
    return f'2027-01-11T10:{minute:02}:00+09:00'


def at(minute):
    return patch.dict(os.environ, HEARTS_NOW=t(minute))


def start(hour):
    return f'2027-01-12T{hour}:00:00+09:00'


def envelope(client, grant):
    return dict(contract_version='1.2.0', requester_id=client.identity['owner_id'],
                owner_id=client.identity['owner_id'], agent_id=grant['agent_id'], roles=['owner'],
                device_session=client.identity['device_session'], grant=grant['grant'])


def source(client, grant, revision):
    return dict(owner_id=client.identity['owner_id'], account_id=grant['account_id'],
                source_ref=grant['source_ref'], source_revision=revision)


def request(client, target, ids, *, revision=7, valid=None, known=None, task=None):
    moment = now().isoformat()
    return dict(envelope(client, target), required_extensions=[], handoff='H02', direction='request',
                target=source(client, target, revision), valid_at=valid or moment, known_at=known or moment,
                required_read_ids=ids, **({'task_id': task} if task else {'opportunity_id': 'o42'}))


class Scene:
    def __init__(self, registry, client):
        self.client = client
        self.registry = registry
        self.api = registry.policies
        self.credentials = (client.credential,)
        self.allowed = {}
        self.api['evidence_resource'] = lambda tx, original: self.allowed.get(original['grant_id'])
        self.mail, self.event = self.connect()

    def connect(self, name='mail-2', agent='career', field='body', purpose='compare'):
        client = self.client
        uri = client.start(operation='connect', agent_id=agent, purpose=purpose,
                           mail_source=name, calendar_source=EVENT)
        header, event = client.call('/v1/access/complete', client.provider.code(uri, 'personal'))['grants']
        origin = client.extend(header, 'body')['grants'][0] if field.startswith('body') else header
        self.allowed[origin['grant_id']] = [field]
        self.allowed[event['grant_id']] = ['start', 'end']
        return client.aws(origin, [field]), client.aws(event, ['start', 'end'])

    def observation(self, grant, read, revision, values, *, occurred=None, corrects=None):
        instant = now().isoformat()
        return dict(envelope(self.client, grant), **{k:v for k,v in source(self.client, grant, revision).items()
                                                    if k != 'owner_id'},
                    handoff='H01', required_extensions=['source_fields.v1'], kind='update',
                    delivery_id='delivery-' + read, read_id=read, consent_version=grant['grant']['consent_version'],
                    occurred_at=occurred or instant, observed_at=instant, received_at=instant, fields_read=list(values),
                    coverage='one', gaps=[], values=values,
                    correction_evidence=[source(self.client, corrects, 2)] if corrects else [])

    def apply(self, grant, row, notice=None, until=None):
        return self.api['apply_observation'](self.credentials, row, grant_id=grant['grant_id'], notice=notice,
                                             valid_to=datetime.fromisoformat(until) if until else None)

    def announce(self, grant, read, hour, *, notice=NOTICE, previous=None, until=None):
        body = dict(start=start(hour))
        if previous:
            body['corrects'] = previous['source_ref']
        row = self.observation(grant, read, 2, {'body': body}, corrects=previous)
        return self.apply(grant, row, notice, until)

    def event_read(self, read='e0', revision=7, hour=14, **options):
        values = dict(start=start(hour), end=start(hour+1))
        return self.apply(self.event, self.observation(self.event, read, revision, values, **options))

    def ask(self, ids, *sources, target=None, **options):
        grant = target or self.event
        return self.api['evidence'](self.credentials, request(self.client, grant, ids, **options),
                                    grant_id=grant['grant_id'], sources=[item['grant_id'] for item in sources])


@contextmanager
def scene():
    with fixture() as (registry, client):
        client.login(str(uuid4()))
        yield Scene(registry, client)
