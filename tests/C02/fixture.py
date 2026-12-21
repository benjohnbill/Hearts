"""Keep clock and provider controls outside the connector, as in K02."""
import os
from contextlib import contextmanager
from dataclasses import replace
from select import select
from subprocess import PIPE, Popen
from urllib.parse import urlsplit
from uuid import uuid4

from tests.replay import replay
from tests.K03.fixture import cluster


EVENT = 'demo-calendar/cal-42'


def clock(time):
    os.environ['HEARTS_NOW'] = f'2027-01-11T{time}:00+09:00'


def start(hour):
    return f'2027-01-12T{hour}:00:00+09:00'


def ready(worker, message):
    if not select([worker.stdout], [], [], 45)[0]:
        raise TimeoutError('scenario did not reach the next clock tick')
    assert worker.stdout.readline().strip() == message


def cases(scenarios):
    with cluster(), replay(witnessed=True, compose=True) as provider:
        for name, expected_reads in scenarios.items():
            provider.control('reset')
            args = ['docker', 'compose', 'run', '--no-deps', '--rm', '-T', 'worker',
                    'python', '-u', '-m', 'tests.C02.scenarios', name, provider.url]
            with Popen(args, text=True, stdin=PIPE, stdout=PIPE) as worker:
                try:
                    ready(worker, 'initial read applied')
                    provider.control('advance', seconds=40*60)
                    if name == 'fixed':
                        provider.control('user_edit', value=dict(start=start(16), end=start(17)))
                    provider.control('advance', seconds=10*60)
                    if name in ('calendar_failure', 'mail_failure'):
                        path = '/calendar' if name == 'calendar_failure' else '/mail'
                        provider.control('fail_read', path=path, status=503)
                    print('refresh', file=worker.stdin, flush=True)
                    if name in ('repeat', 'changed_checkpoint'):
                        ready(worker, 'advance')
                        provider.control('advance', seconds=180)
                        print('advanced', file=worker.stdin, flush=True)
                    assert worker.wait(timeout=45) == 0, name
                finally:
                    if worker.poll() is None:
                        worker.stdin.close()
                        worker.wait(timeout=10)
            view = provider.control('observe')
            assert view['dispatch_coverage'] == 'complete'
            assert view['counts'] == [0, 0, 0] and not view['dispatches'] and not view['destination_requests']
            assert len(view['user_edits']) == int(name == 'fixed')
            if name == 'fixed':
                assert view['user_edits'][0]['at'] == '2027-01-11T10:50:00+09:00'
            assert len(view['reads']) == expected_reads, name
            assert all(row['account_id'] == 'demo-personal' for row in view['reads'])
            for i, row in enumerate(view['reads'][2:], 2):
                minute = '03' if i >= 4 and name in ('repeat', 'changed_checkpoint') else '00'
                assert row['at'] == f'2027-01-11T11:{minute}:00+09:00'
            print(name, 'passed, witnessed reads', expected_reads, 'zero writes')


@contextmanager
def connected(url):
    from server.calendar.evidence.module import Refresh
    from server.google.read.wire import Binding, CALENDAR
    from tests.K04.fixture import fixture, route
    from tests.replay.transport import transport

    clock('10:10')
    with fixture() as (registry, client), transport(urlsplit(url).netloc) as proxy:
        owner = client.login(str(uuid4()))['owner_id']
        uri = client.start(operation='connect', agent_id='career', purpose='compare',
                           mail_source='mail-2', calendar_source=EVENT)
        headers, event = client.call('/v1/access/complete', client.provider.code(uri, 'personal'))['grants']
        body, = client.extend(headers, 'body')['grants']
        bindings, processing = {}, {}
        for grant, fields in ((event, CALENDAR), (body, ('body',))):
            operation = grant['operation']
            bindings[grant['grant_id']] = Binding(owner, grant['account_id'], 'career', 'demo-personal',
                                                  grant['source_ref'], operation, fields)
            processing[operation] = client.call('/v1/access/grants', dict(
                route(grant), operation='aws', recipient='hearts', purpose='compare', channel='internal',
                fields=list(fields), valid_until='2027-01-11T11:09:00+09:00'))
        registry.policies['google_read'].configure_replay(f'http://127.0.0.1:{proxy.server_port}', bindings)
        initial = Refresh(event['account_id'], 'career', 'o42', 1, 'r0', processing['calendar']['grant_id'],
                          (processing['body']['grant_id'],))
        yield registry, client, processing, initial, replace(initial, generation=2, refresh_id='r1')
