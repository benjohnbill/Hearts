"""Independent provider clock and effect witness for C03."""
from subprocess import PIPE, Popen

from tests.C02.fixture import ready, start
from tests.K03.fixture import cluster
from tests.replay import replay


def cases(*names):
    with cluster(), replay(witnessed=True, compose=True) as provider:
        for name in names:
            provider.control('reset')
            args = ['docker', 'compose', 'run', '--no-deps', '--rm', '-T', 'worker',
                    'python', '-u', '-m', 'tests.C03.scenarios', name, provider.url]
            with Popen(args, text=True, stdin=PIPE, stdout=PIPE) as worker:
                try:
                    ready(worker, 'deferred')
                    provider.control('advance', seconds=40*60)
                    if name == 'fixed':
                        provider.control('user_edit', value=dict(start=start(16), end=start(17)))
                    if name == 'short':
                        provider.control('user_edit', value=dict(start=start(14), end=start(14).replace('14:00', '14:30')))
                    if name == 'guests':
                        provider.control('user_edit', attendees=['guest'])
                    if name == 'repeat':
                        latest = dict(source_ref='mail-2', source_revision=2, body={'start': start(16)})
                        old = dict(latest, source_revision=1, body={'start': start(13)})
                        provider.control('pages', pages=[[latest, latest, old]])
                    provider.control('advance', seconds=10*60)
                    if name in ('calendar_failure', 'mail_failure'):
                        path = '/calendar' if name == 'calendar_failure' else '/mail'
                        provider.control('fail_read', path=path, status=503)
                    print('wake', file=worker.stdin, flush=True)
                    if name in ('repeat', 'revised', 'resolved_later'):
                        ready(worker, 'reread')
                        provider.control('advance', seconds=180)
                        if name == 'resolved_later':
                            provider.control('user_edit', value=dict(start=start(16), end=start(17)))
                        if name == 'revised':
                            provider.control('user_edit', value=dict(start=start(14), end=start(16)))
                        print('next', file=worker.stdin, flush=True)
                    assert worker.wait(timeout=45) == 0, name
                finally:
                    if worker.poll() is None:
                        worker.stdin.close()
                        worker.wait(timeout=10)
            view = provider.control('observe')
            assert view['dispatch_coverage'] == 'complete'
            assert view['counts'] == [0, 0, 0] and not view['dispatches'] and not view['destination_requests']
            assert len(view['user_edits']) == int(name in ('fixed', 'short', 'guests', 'revised', 'resolved_later'))
            if name == 'fixed':
                assert view['user_edits'][0]['at'] == '2027-01-11T10:50:00+09:00'
            times = ['10:10'] * 2 + ['11:00'] * (1 if name == 'calendar_failure' else 2)
            if name in ('repeat', 'revised', 'resolved_later'):
                times.extend(['11:03'] * 2)
            assert [r['at'] for r in view['reads']] == [f'2027-01-11T{t}:00+09:00' for t in times]
            print(name, 'passed, witnessed reads', len(times), 'zero writes')
