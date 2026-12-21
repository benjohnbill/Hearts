"""Observe reads, dispatches and effects outside the API process."""
from subprocess import PIPE, Popen

from tests.C02.fixture import ready, start
from tests.K03.fixture import cluster, compose
from tests.replay import replay


def cases(*names):
    with cluster(), replay(witnessed=True, compose=True) as provider:
        for name in names:
            provider.control('reset')
            provider.control('advance', seconds=3000 if name == 'earlier' else 2400)
            args = ['run', '--rm', '--no-deps', '-T', 'api', 'python', '-m',
                    'tests.C06.scenarios', name, provider.url]
            if name == 'target':
                with Popen(['docker', 'compose', *args], text=True, stdin=PIPE, stdout=PIPE) as worker:
                    ready(worker, 'approved')
                    provider.control('advance', seconds=60)
                    provider.control('user_edit', value=dict(start=start(15), end=start(16)))
                    print('refresh', file=worker.stdin, flush=True)
                    assert worker.wait(timeout=45) == 0
            else:
                compose(*args)
            view = provider.control('observe')
            assert len(view['reads']) == (4 if name in ('refresh', 'target') else 2)
            assert view['dispatch_coverage'] == 'complete' and not view['dispatches']
            assert view['counts'] == [0, 0, 0] and not view['destination_requests']
            print(name, 'passed, zero writes')
