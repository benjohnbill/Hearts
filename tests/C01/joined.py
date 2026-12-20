"""The connector and its loopback witness share a worker. K02 owns the upstream."""
import os
import sys
from contextlib import contextmanager
from unittest import TestCase
from uuid import uuid4
from unittest.mock import patch
from urllib.parse import urlsplit

from server.google.read.wire import Binding, CALENDAR
from tests.K04.fixture import fixture
from tests.replay.transport import transport


@contextmanager
def connected(endpoint):
    with fixture() as (registry, client):
        owner = client.login(str(uuid4()))['owner_id']
        start = client.start(operation='connect', agent_id='career', purpose='compare',
                             mail_source='mail-2', calendar_source='demo-calendar/cal-42')
        headers, calendar = client.call('/v1/access/complete', client.provider.code(start, 'personal'))['grants']
        body, = client.extend(headers, 'body')['grants']
        reader = registry.policies['google_read']
        bindings, grants = {}, {}
        for original in (headers, body, calendar):
            op = original['operation']
            fields = CALENDAR if op == 'calendar' else (op,)
            bindings[original['grant_id']] = Binding(owner, original['account_id'], 'career', 'demo-personal',
                                                     original['source_ref'], op, fields)
            grants[op] = original, client.aws(original, list(fields))
        reader.configure_replay(endpoint, bindings)

        def read(operation, **overrides):
            original, cloud = grants[operation]
            params = dict(grant_id=original['grant_id'], aws_grant_id=cloud['grant_id'])
            return reader((client.credential,), **(params | overrides))

        yield registry, client, grants, read


def positive(client, grants, read):
    headers = read('headers').observation
    assert headers['source_revision'] == 2 and headers['values']['headers']['author_zone'] == 'Asia/Seoul'
    assert 'body' not in headers['values'] and '16:00' not in str(headers['values'])
    body = read('body').observation
    assert body['values'] == {'body': {'start': '2027-01-12T16:00:00+09:00'}}
    assert body['read_id'] != headers['read_id'] and body['source_revision'] == 2
    assert body['source_ref'] == 'mail-2' and body['fields_read'] == ['body']
    event = read('calendar').observation
    assert event['source_ref'] == 'demo-calendar/cal-42' and event['source_revision'] == 7
    assert event['values']['start'] == '2027-01-12T14:00:00+09:00'
    assert event['values']['end'] == '2027-01-12T15:00:00+09:00'
    assert event['values']['attendees'] == [] and event['values']['recurrence'] is None
    with patch.dict(os.environ, HEARTS_NOW='2027-01-11T10:24:59+09:00'):
        assert read('body').observation is None
    with patch.dict(os.environ, HEARTS_NOW='2027-01-11T10:25:00+09:00'):
        refreshed = read('body').observation
        assert refreshed['read_id'] != body['read_id'] and refreshed['source_revision'] == 2
    client.revoke(grants['body'][0])
    with TestCase().assertRaises(PermissionError):
        read('body', signal='after-withdrawal')
    assert len(client.call('/v1/access/history')) == 4


def negative(client, grants, read):
    for override in (None, grants['calendar'][1]['grant_id']):
        with TestCase().assertRaises(PermissionError):
            read('body', aws_grant_id=override)
    restored = read('calendar')
    assert restored.history_gap == 'expired_sync' and restored.observation['gaps'] == ['expired_sync']
    absent = read('headers')
    assert absent.gap == 'not_found' and not absent.observation and absent.last_complete is None
    client.revoke(grants['calendar'][1])
    with TestCase().assertRaises(PermissionError):
        read('calendar', signal='after-withdrawal')
    assert [item['outcome'] for item in client.call('/v1/access/history')] == ['failed', 'succeeded', 'failed']


if __name__ == '__main__':
    with transport(urlsplit(sys.argv[2]).netloc) as local:
        with connected(f'http://127.0.0.1:{local.server_port}') as (_, client, grants, read):
            (negative if sys.argv[1] == 'negative' else positive)(client, grants, read)
