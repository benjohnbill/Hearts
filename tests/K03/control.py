"""Read production status over HTTP using the K01 consumer and published schema."""
from tests.K03.examples import STEP
from tests.K01.checks import progress_with_fields, request


def repeated_credentials(url, path, current, history):
    # Send separate HTTP fields without a cookie jar or a dict collapsing duplicates.
    header = 'X-Device-Session'
    valid = (header, 'fixture-header')
    other = (header, 'fixture-other')
    quoted = ('Cookie', 'hearts_session="authorized-fixture"')
    conflict = ('Cookie', 'hearts_session=fixture-other')
    cases = [
        ('quoted', [quoted], True),
        ('agreeing', [valid, quoted], True),
        ('repeated agreeing', [valid, (header, 'authorized-fixture')], True),
        ('conflicting headers', [valid, other], False),
        ('reversed headers', [other, valid], False),
        ('conflicting cookies', [quoted, conflict], False),
        ('reversed cookies', [conflict, quoted], False),
        ('same field', [('Cookie', 'hearts_session=fixture-other; hearts_session=authorized-fixture')], False),
        ('unknown first', [('Cookie', 'hearts_session=unknown; hearts_session=authorized-fixture')], False),
        ('empty first', [('Cookie', 'hearts_session=; hearts_session=authorized-fixture')], False),
    ]
    for suffix, body in (('', current), ('/history', history)):
        for name, fields, allowed in cases:
            wanted = (200, body) if allowed else (403, {'code': 'not_permitted'})
            assert progress_with_fields(url, path + suffix, fields) == wanted, (suffix, name)
    print(f'{2 * len(cases)} independent HTTP credential checks passed')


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
    if expected == 1:
        repeated_credentials(url, path, current, history)
    if expected == 4:
        assert (current['state'], current['checkpoint'], current['assignment_revision']) == ('pending', 'needs-proof', 3)
        assert 'attempt_id' not in current
    else:
        assert current['checkpoint'] == 'before-check'
