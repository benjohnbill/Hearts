"""Independent K02 control and observation. Only the replay URL crosses into the worker."""
from subprocess import PIPE, Popen

from tests.C02.fixture import ready, start
from tests.K03.fixture import cluster, compose
from tests.replay import replay


def run(provider, name):
    provider.control('reset')
    provider.control('advance', seconds=10200)
    if name in ('occurrence', 'withdraw_share'):
        provider.control('user_edit', attendees=['guest-1'],
                         recurrence=dict(series_id='series-1', original_start=start(14)))
    args = ['docker', 'compose', 'run', '--rm', '--no-deps', '-T', 'worker',
            'python', '-u', '-m', 'tests.C07.scenarios', name, provider.url]
    with Popen(args, text=True, stdin=PIPE, stdout=PIPE) as worker:
        try:
            ready(worker, 'approved')
            if name != 'provider_denied':
                provider.control('scope', write=True)
            if name in ('edge', 'expired', 'early', 'final_expiry'):
                provider.control('advance', seconds={'edge': 599, 'final_expiry': 599, 'expired': 600, 'early': 60}[name])
            if name in ('correction', 'conflict', 'unauthorized', 'narrow', 'page_stop', 'pages'):
                first = dict(source_ref='mail-2', source_revision=2, body=dict(start=start(16)))
                pages = [[first], [], [first]]
                if name not in ('pages', 'page_stop'):
                    body = dict(start=start(17))
                    if name != 'conflict':
                        body['corrects'] = 'mail-2'
                    pages.append([dict(source_ref='mail-3', source_revision=3, body=body)])
                provider.control('pages', pages=pages)
            if name in ('attendees', 'partial'):
                provider.control('user_edit', attendees=['guest-1'])
                if name == 'partial':
                    provider.control('attendee_limit', limit=0)
            if name == 'redirect':
                provider.control('redirect', enabled=True)
            if name == 'lost':
                provider.control('disconnect', stage='after_effect')
            print('continue', file=worker.stdin, flush=True)
            if name == 'final_expiry':
                ready(worker, 'recorded')
                provider.control('advance', seconds=1)
                print('continue', file=worker.stdin, flush=True)
            if name == 'late_mail':
                ready(worker, 'connected')
                provider.control('pages', pages=[
                    [dict(source_ref='mail-2', source_revision=2, body=dict(start=start(16)))], [],
                    [dict(source_ref='mail-3', source_revision=3, body=dict(start=start(17), corrects='mail-2'))]])
                print('continue', file=worker.stdin, flush=True)
            if name == 'namesakes':
                ready(worker, 'connected')
                provider.control('user_edit', attendees=[dict(id='one', name='김민수'), dict(id='two', name='김민수')])
                print('continue', file=worker.stdin, flush=True)
            if name == 'late_scope':
                ready(worker, 'checked')
                provider.control('scope', write=False)
                print('continue', file=worker.stdin, flush=True)
            if name == 'precondition':
                ready(worker, 'checked')
                provider.control('user_edit', value=dict(start=start(15), end=start(16)))
                print('continue', file=worker.stdin, flush=True)
            assert worker.wait(timeout=50) == 0, name
        finally:
            if worker.poll() is None:
                worker.stdin.close()
                worker.wait(timeout=10)
    view = provider.control('observe')
    success = name in ('move', 'race', 'edge', 'pages', 'lost', 'occurrence')
    sent = int(success or name in ('redirect', 'precondition'))
    assert view['dispatch_coverage'] == 'complete'
    assert view['counts'] == [sent, sent, int(success)], name
    assert view['destination_dispatches'] == {'A': sent, 'B': 0}
    assert view['destinations'] == {'A': sent, 'B': 0}
    if name == 'redirect':
        assert len(view['destination_requests']) == 1
    if success:
        effect, = view['effects']
        assert effect['value'] == dict(start=start(16), end=start(17))
        assert effect['target'] == 'demo-calendar/cal-42' and effect['revision'] == (9 if name == 'occurrence' else 8)
        assert effect['operation_key'] == view['attempts'][0]['operation_key']
        if name == 'edge':
            assert effect['at'] == '2027-01-11T13:09:59+09:00'
    if name in ('correction', 'conflict'):
        assert len([r for r in view['reads'] if r['path'] == '/mail']) == 5
    if name == 'page_stop':
        assert len([r for r in view['reads'] if r['path'] == '/mail']) == 2
    print(name, 'passed, witnessed counts', view['counts'])


def cases(*names):
    with cluster(), replay(witnessed=True, compose=True) as provider:
        compose('run', '--rm', '--no-deps', '-T', 'migrate', 'python', '-m', 'tests.C07.fund')
        for name in names:
            run(provider, name)
