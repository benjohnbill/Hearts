"""Keep the provider and observed effect counts outside the product process."""
from subprocess import PIPE, Popen

from tests.C02.fixture import ready
from tests.K03.fixture import cluster
from tests.replay import replay


def cases(*names):
    with cluster(), replay(witnessed=True, compose=True) as provider:
        for name in names:
            provider.control('reset')
            provider.control('advance', seconds=50*60)
            args = ['docker', 'compose', 'run', '--no-deps', '--rm', '-T', 'worker',
                    'python', '-u', '-m', 'tests.C04.scenarios', name, provider.url]
            with Popen(args, text=True, stdin=PIPE, stdout=PIPE) as worker:
                try:
                    ready(worker, 'K01 accepted')
                    if name in ('later', 'edit_later'):
                        ready(worker, 'deferred')
                        provider.control('advance', seconds=180)
                        print('wake', file=worker.stdin, flush=True)
                    assert worker.wait(timeout=50) == 0, name
                finally:
                    if worker.poll() is None:
                        worker.stdin.close()
                        worker.wait(timeout=10)
            view = provider.control('observe')
            assert view['dispatch_coverage'] == 'complete'
            assert view['counts'] == [0, 0, 0] and not view['dispatches'] and not view['destination_requests']
            assert len(view['reads']) == (4 if name in ('later', 'reject', 'block', 'older', 'edit_later', 'regrant', 'replacement') else 2), name
            print(name, 'passed, zero writes')
