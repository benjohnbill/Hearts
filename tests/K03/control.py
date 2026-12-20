"""Read production status over HTTP using the K01 consumer and published schema."""
from tests.K03.examples import STEP
from tests.K01.checks import request


def status(expected):
    url = 'http://127.0.0.1:8000'
    path = '/v1/tasks/%s/steps/%s' % STEP
    assert request(url, path, session='unknown') == (403, {'code': 'not_permitted'})
    assert request(url, path, session='fixture-mismatch') == (403, {'code': 'not_permitted'})
    assert request(url, path, session='web-1') == (403, {'code': 'not_permitted'})
    code, current = request(url, path, session='fixture-header')
    assert code == 200 and current['state_revision'] == expected
    assert current['device_session'] == 'web-1' and 'fixture-header' not in str(current)
    code, history = request(url, path + '/history', session='fixture-header')
    assert code == 200 and history[-1] == current
    assert [step['state_revision'] for step in history] == list(range(1, expected + 1))
    if expected == 4:
        assert (current['state'], current['checkpoint'], current['assignment_revision']) == ('pending', 'needs-proof', 3)
        assert 'attempt_id' not in current
    else:
        assert current['checkpoint'] == 'before-check'
