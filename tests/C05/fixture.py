"""The provider witness runs outside the product process."""
from tests.K03.fixture import cluster, compose
from tests.replay import replay


def cases(*names):
    with cluster(), replay(witnessed=True, compose=True) as provider:
        for name in names:
            provider.control('reset')
            provider.control('advance', seconds=3000)
            compose('run', '--rm', '--no-deps', '-T', 'api', 'python', '-m',
                    'tests.C05.scenarios', name, provider.url)
            view = provider.control('observe')
            assert len(view['reads']) == (4 if name == 'refresh' else 2) and view['dispatch_coverage'] == 'complete'
            assert view['counts'] == [0, 0, 0] and not view['dispatches'] and not view['destination_requests']
            print(name, 'passed, zero writes')
