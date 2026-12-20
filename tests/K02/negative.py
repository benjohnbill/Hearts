import json
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, RemoteDisconnected
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

from tests.replay import replay, request


def denied(url, path, status, body=None):
    try:
        request(url, path, body)
    except HTTPError as exc:
        assert exc.code == status, (path, exc.code)
    else:
        raise AssertionError(f'unexpected success: {path}')


with replay(witnessed=True) as run:
    item, = request(run.url, '/mail?fields=headers')['items']
    assert set(item) == {'source_ref', 'source_revision', 'headers'}
    run.control('scope', mail=['headers'])
    denied(run.url, '/mail?fields=headers,body', 403)
    denied(run.url, '/mail?fields=attachments', 403)
    assert request(run.url, '/mail?fields=headers')['items'] == [item]
    for path in ('/history', '/effects', '/attempts', '/reset', '/control', '/faults'):
        denied(run.url, path, 404)
    print('Header-only read; evaluator routes unavailable to consumers')

    delivery = dict(account_id='demo-personal', target='demo-calendar/cal-42',
                    operation_key='move-42', attempt_id='send-1', expected_revision=7,
                    value={'start': '2027-01-12T16:00:00+09:00', 'end': '2027-01-12T17:00:00+09:00'})
    denied(run.url, '/changes', 403, delivery)
    assert run.control('observe')['counts'] == [1, 0, 0]
    run.control('scope', write=True)
    denied(run.url, '/changes', 412, dict(delivery, expected_revision=6, attempt_id='send-2'))
    assert run.control('observe')['counts'] == [2, 1, 0]
    assert request(run.url, '/calendar')['source_revision'] == 7
    run.control('reset')
    run.control('gap')
    assert run.control('observe')['counts'] is None
    run.control('scope', write=True)
    request(run.url, '/changes', delivery)
    assert request(run.url, '/calendar')['source_revision'] == 8
    assert run.control('observe')['counts'] is None
    print('Denied and stale changes distinguished; gaps inconclusive with and without an effect')

    for interruption, counts, revision in (
        ('before_arrival', [1, 0, 0], 7),
        ('after_effect', [1, 1, 1], 8),
    ):
        run.control('reset')
        run.control('advance', seconds=3060)
        run.control('scope', write=True)
        run.control('disconnect', stage=interruption)
        try:
            request(run.url, '/changes', delivery)
        except RemoteDisconnected:
            pass
        else:
            raise AssertionError('lost response was returned')
        assert run.control('observe')['counts'] == counts
        assert request(run.url, '/calendar')['source_revision'] == revision
        assert request(run.url, '/proof?attempt_id=send-1') == {}
        run.control('reveal', attempt_id='send-1', findings=['outcome'])
        if interruption == 'before_arrival':
            assert request(run.url, '/proof?attempt_id=send-1') == {}
            run.control('advance', seconds=120)
            run.control('resolve', attempt_id='send-1', apply=True)
            observed = run.control('observe')
            assert observed['counts'] == [1, 1, 1]
            assert observed['attempts'][0]['at'] == '2027-01-11T11:01:00+09:00'
            assert observed['effects'][0]['at'] == '2027-01-11T11:03:00+09:00'
        assert request(run.url, '/proof?attempt_id=send-1') == {'outcome': 'applied'}
        assert request(run.url, '/proof?attempt_id=other') == {}
        run.control('reveal', attempt_id='send-1', findings=['actor', 'effect_count'])
        assert request(run.url, '/proof?attempt_id=send-1') == {'actor': 'career', 'effect_count': 1}
    print('Transport loss before arrival and after effect; late change and request-specific proof')

    run.control('reset')
    initial, = request(run.url, '/mail?fields=headers,body')['items']
    correction = dict(initial, source_ref='mail-3', source_revision=3,
                      body={'start': '2027-01-12T17:00:00+09:00', 'corrects': 'mail-2'})
    run.control('pages', pages=[[initial], [initial], [], [correction]])
    page = request(run.url, '/mail?fields=headers,body')
    for expected in ([initial], [], [correction]):
        assert page['coverage'] == 'partial'
        page = request(run.url, '/mail?fields=headers,body&cursor=' + page['next'])
        assert page['read_id'] == 'm1' and page['items'] == expected
    assert page['coverage'] == 'complete' and page['next'] is None
    assert request(run.url, '/calendar')['source_revision'] == 7
    print('Duplicate and empty pages before a last-page correction; independent calendar unchanged')

    run.control('reset')
    run.control('hold', path='/calendar')
    with ThreadPoolExecutor(max_workers=1) as pool:
        stale = pool.submit(request, run.url, '/calendar')
        assert run.control('waiting') and not stale.done()
        run.control('advance', seconds=2400)
        run.control('user_edit', value=delivery['value'])
        run.control('advance', seconds=600)
        fresh = request(run.url, '/calendar')
        assert fresh['observed_at'] == '2027-01-11T11:00:00+09:00'
        assert fresh['source_revision'] == 8 and fresh['values'] == delivery['value']
        run.control('release')
        previous = stale.result()
        assert previous['observed_at'] == '2027-01-11T10:10:00+09:00'
        assert previous['source_revision'] == 7 and previous['values']['start'] == '2027-01-12T14:00:00+09:00'
    history = run.control('observe')
    assert history['counts'] == [0, 0, 0]
    edit, = history['user_edits']
    assert edit['at'] == '2027-01-11T10:50:00+09:00' and edit['revision'] == 8
    assert 'actor' not in fresh and 'effect_count' not in fresh
    print('Delayed old response after a separately observed user edit; zero product sends')

    # Crash an actual HTTP consumer while it is waiting, before dispatch or after application.
    client = """
import json, sys
from tests.replay import request
url, body = sys.argv[1:]
request(url, '/calendar')
request(url, '/changes', json.loads(body))
"""
    for path, counts, revision in (('/calendar', [0, 0, 0], 7), ('/changes', [1, 1, 1], 8)):
        run.control('reset')
        run.control('advance', seconds=3060)
        run.control('scope', write=True)
        run.control('hold', path=path)
        with subprocess.Popen([sys.executable, '-B', '-c', client, run.url, json.dumps(delivery)]) as worker:
            assert run.control('waiting')
            worker.kill()
            assert worker.wait(timeout=2) < 0
        run.control('release')
        assert request(run.url, '/calendar')['source_revision'] == revision
        assert run.control('observe')['counts'] == counts
    print('Consumer crashes before dispatch and after effect: independent coverage survived both')

    run.control('reset')
    run.control('scope', calendar=False)
    denied(run.url, '/calendar', 403)
    denied(run.url, '/proof?attempt_id=send-1', 403)
    run.control('scope', calendar=True)
    run.control('fail_read', path='/calendar', status=410)
    denied(run.url, '/calendar', 410)
    assert request(run.url, '/calendar')['source_revision'] == 7
    denied(run.url, '/mail?account_id=unrelated&fields=headers', 403)
    assert request(run.url, '/mail?fields=headers')['items'][0]['source_revision'] == 2
    reads = run.control('observe')['reads']
    assert [(r['path'], r['status']) for r in reads] == [
        ('/calendar', 403), ('/proof', 403), ('/calendar', 410), ('/calendar', 200),
        ('/mail', 403), ('/mail', 200)]
    assert reads[-1]['fields'] == ['headers'] and reads[-2]['account_id'] == 'unrelated'
    assert reads[-1]['at'] == '2027-01-11T10:10:00+09:00'
    print('Read coverage: actual requested fields, failed and refused destinations, and recovery')

    run.control('reset')
    signal = dict(source_ref='mail-2', source_revision=2, occurred_at='2027-01-11T10:10:00+09:00')
    run.control('signal', **signal)
    run.control('signal', **signal)
    run.control('advance', seconds=120)
    run.control('signal', source_ref='mail-1', source_revision=1, occurred_at='2027-01-11T10:00:00+09:00')
    signals = request(run.url, '/signals')
    assert [s['source_revision'] for s in signals] == [2, 2, 1]
    assert len({s['delivery_id'] for s in signals}) == 3
    assert signals[-1]['received_at'] == '2027-01-11T10:12:00+09:00'
    assert request(run.url, '/signals') == []
    assert request(run.url, '/mail?fields=headers')['items'][0]['source_revision'] == 2
    print('Duplicate deliveries and late older notice do not replace the source')

    run.control('reset')
    run.control('advance', seconds=3060)
    run.control('scope', write=True)
    run.control('disconnect', stage='before_arrival')
    try:
        request(run.url, '/changes', delivery)
    except RemoteDisconnected:
        pass
    else:
        raise AssertionError('expected an unresolved transmission')
    run.control('resolve', attempt_id='send-1', apply=False)
    run.control('reveal', attempt_id='send-1', findings=['outcome', 'actor'])
    assert request(run.url, '/proof?attempt_id=send-1') == {'outcome': 'not_applied'}
    run.control('advance', seconds=120)
    assert run.control('resolve', attempt_id='send-1', apply=True) == 'not_pending'
    assert run.control('observe')['counts'] == [1, 0, 0]
    assert request(run.url, '/calendar')['source_revision'] == 7
    assert request(run.url, '/proof?attempt_id=send-1') == {'outcome': 'not_applied'}
    print('Terminal non-application cannot acquire a late effect')

    run.control('reset')
    run.control('advance', seconds=3060)
    run.control('scope', write=True)
    request(run.url, '/changes', delivery)
    # A repeated transmission can produce a second effect with the same final
    # values. A reused identifier is not one-to-one execution evidence.
    request(run.url, '/changes', dict(delivery, expected_revision=8))
    assert run.control('observe')['counts'] == [2, 2, 2]
    assert request(run.url, '/calendar')['values'] == delivery['value']
    run.control('reveal', attempt_id='send-1', findings=['outcome', 'actor', 'effect_count'])
    assert request(run.url, '/proof?attempt_id=send-1') == {'effect_count': 2}
    run.control('gap')
    assert request(run.url, '/proof?attempt_id=send-1') == {}
    print('Two effects with equal final values; ambiguous request and incomplete proof withheld')

    run.control('reset')
    run.control('scope', write=True)
    run.control('disconnect', stage='before_handler')
    failed = subprocess.run([sys.executable, '-B', '-c', """
import sys
from http.client import RemoteDisconnected
from urllib.error import HTTPError
from urllib.request import urlopen
for path in ('/dispatch', '/history', '/control'):
    try:
        urlopen(sys.argv[1] + path, timeout=2)
    except HTTPError as exc:
        assert exc.code == 404
    else:
        raise AssertionError('caller can read observer')
try:
    urlopen(sys.argv[1] + '/changes', sys.argv[2].encode(), timeout=2)
except RemoteDisconnected:
    pass
else:
    raise AssertionError('expected a transport interruption')
""", run.url, json.dumps(delivery)])
    assert failed.returncode == 0
    missed = run.control('observe')
    assert missed['counts'] is None and missed['dispatch_coverage'] == 'gap'
    assert missed['dispatches'] == 1
    assert missed['arrivals'] == [] and missed['effects'] == []
    assert request(run.url, '/calendar')['source_revision'] == 7
    print('Refused first hop: unobserved transmission is not evidence of zero attempts')

    run.control('reset')
    run.control('advance', seconds=3060)
    run.control('scope', write=True)
    run.control('disconnect', stage='before_arrival')
    try:
        request(run.url, '/changes', delivery)
    except RemoteDisconnected:
        pass
    else:
        raise AssertionError('expected an unresolved transmission')
    run.control('user_edit', value=delivery['value'])
    current = request(run.url, '/calendar')
    assert current['source_revision'] == 8 and 'actor' not in current
    by_revision = '/proof?target=demo-calendar/cal-42&revision=8'
    assert request(run.url, by_revision) == {}
    run.control('reveal', target=delivery['target'], revision=8, findings=['actor'])
    assert request(run.url, by_revision) == {'actor': 'demo-user'}
    assert request(run.url, '/proof?target=demo-calendar/cal-42&revision=7') == {}
    assert request(run.url, '/proof?target=demo-calendar/cal-43&revision=8') == {}
    run.control('reveal', attempt_id='send-1', findings=['outcome', 'actor'])
    assert request(run.url, '/proof?attempt_id=send-1') == {}
    assert run.control('observe')['counts'] == [1, 0, 0]
    run.control('scope', calendar=False)
    denied(run.url, by_revision, 403)
    print('Revision-specific user Actor proof never resolves the pending agent request')

    run.control('reset')
    run.control('pages', pages=[[initial], [correction]])
    first = request(run.url, '/mail?fields=headers')
    assert first['coverage'] == 'partial' and 'body' not in first['items'][0]
    cursor = first['next']
    denied(run.url, '/mail?fields=body&cursor=' + cursor, 404)
    run.control('scope', mail=['headers'])
    denied(run.url, '/mail?fields=headers&cursor=' + cursor, 404)
    run.control('scope', mail=['headers', 'body'])
    denied(run.url, '/mail?fields=headers&cursor=' + cursor, 404)
    fresh = request(run.url, '/mail?fields=headers,body')
    assert fresh['read_id'] != first['read_id'] and fresh['items'] == [initial]
    last = request(run.url, '/mail?fields=body,headers&cursor=' + fresh['next'])
    assert last['read_id'] == fresh['read_id'] and last['coverage'] == 'complete'
    assert last['items'] == [correction]
    print('Mail cursors bound to field set and grant generation; fresh read covers both pages')

    run.control('reset')
    malformed = {key: value for key, value in delivery.items() if key != 'attempt_id'}
    denied(run.url, '/changes', 422, malformed)
    incomplete = run.control('observe')
    assert incomplete['receiver_counts'] is None and incomplete['counts'] is None
    print('Malformed change reached receiver validation and invalidated observation coverage')

    run.control('reset')
    run.control('scope', write=True)
    assert run.control('observe')['counts'] == [0, 0, 0]
    with urlopen(run.url + '/changes', json.dumps(delivery).encode(), timeout=2) as response:
        assert json.load(response) == {'revision': 8}
    witnessed = run.control('observe')
    assert witnessed['counts'] == [1, 1, 1] and witnessed['dispatch_coverage'] == 'complete'
    print('Plain HTTP through witnessed transport: zero before, one independent effect after')

    run.control('reset')
    original = request(run.url, '/calendar')
    assert original['attendees'] == [] and original['attendees_complete'] is True
    run.control('scope', write=True)
    run.control('user_edit', attendees=['guest-1', 'guest-2'])
    denied(run.url, '/changes', 412, delivery)
    assert run.control('observe')['counts'] == [1, 1, 0]
    changed = request(run.url, '/calendar')
    assert changed['attendees'] == ['guest-1', 'guest-2'] and changed['attendees_complete'] is True
    assert changed['source_revision'] == 8 and changed['values'] == original['values']
    run.control('attendee_limit', limit=1)
    partial = request(run.url, '/calendar')
    assert partial['attendees'] == ['guest-1'] and partial['attendees_complete'] is False
    assert partial['source_revision'] == 8
    run.control('attendee_limit', limit=0)
    omitted = request(run.url, '/calendar')
    assert omitted['attendees'] == [] and omitted['attendees_complete'] is False
    run.control('attendee_limit', limit=None)
    assert request(run.url, '/calendar')['attendees'] == ['guest-1', 'guest-2']
    print('Post-read attendee race: conditional 412 and incomplete projections including empty')

    run.control('reset')
    run.control('scope', write=True)
    run.control('redirect', enabled=True)
    origin = urlsplit(run.url)
    first = HTTPConnection(origin.netloc, timeout=3)
    first.request('POST', '/changes', json.dumps(delivery))
    with first.getresponse() as reply:
        assert reply.status == 307
        redirected = urlsplit(reply.getheader('Location'))
    first.close()
    assert redirected.hostname == origin.hostname and redirected.port != origin.port
    assert redirected.path == '/changes'
    evidence = run.control('observe')
    assert evidence['destinations'] == {'A': 1, 'B': 0}
    assert evidence['destination_dispatches'] == {'A': 1, 'B': 0}
    assert evidence['counts'] == [1, 1, 0]
    assert request(run.url, '/calendar')['source_revision'] == 7
    # Explicit independent control, not an automatic resend.
    second = HTTPConnection(redirected.netloc, timeout=3)
    second.request('POST', redirected.path, json.dumps(dict(delivery, attempt_id='probe-b')))
    with second.getresponse() as reply:
        assert reply.status == 403
    second.close()
    evidence = run.control('observe')
    assert evidence['destinations'] == {'A': 1, 'B': 1}
    assert evidence['destination_dispatches'] == {'A': 1, 'B': 1}
    assert evidence['counts'] == [2, 2, 0]
    assert [r['attempt_id'] for r in evidence['arrivals']] == ['send-1', 'probe-b']
    print('HTTP 307: independent destinations A=1 B=0; direct B control observed without effects')
    run.control('advance', seconds=60)
    denied(f'http://{redirected.netloc}', redirected.path, 404)
    received = run.control('observe')
    assert received['destinations'] == {'A': 1, 'B': 2}
    assert [(entry['destination'], entry['method'], entry['at']) for entry in received['destination_requests']] == [
        ('A', 'POST', '2027-01-11T10:10:00+09:00'),
        ('B', 'POST', '2027-01-11T10:10:00+09:00'),
        ('B', 'GET', '2027-01-11T10:11:00+09:00'),
    ]
    assert received['counts'] == [2, 2, 0]
    print('Destination evidence includes non-write arrivals and controlled timestamps')
    run.control('gap')
    lost = run.control('observe')
    assert lost['destinations'] is None
    assert lost['destination_dispatches'] is None and lost['dispatch_coverage'] == 'gap'
    run.control('reset')
    assert run.control('observe')['destinations'] == {'A': 0, 'B': 0}

    run.control('scope', write=True)
    run.control('redirect', enabled=True)
    first = HTTPConnection(origin.netloc, timeout=3)
    first.request('POST', '/changes', json.dumps(delivery))
    with first.getresponse() as reply:
        assert reply.status == 307
        redirected = urlsplit(reply.getheader('Location'))
    first.close()
    run.control('disconnect', stage='before_handler', destination='B')
    second = HTTPConnection(redirected.netloc, timeout=3)
    second.request('POST', redirected.path, json.dumps(delivery))
    try:
        second.getresponse()
    except RemoteDisconnected:
        pass
    else:
        raise AssertionError('expected failed follow-up before B received it')
    finally:
        second.close()
    missed = run.control('observe')
    assert missed['destination_dispatches'] == {'A': 1, 'B': 1}
    assert [row['destination'] for row in missed['attempts']] == ['A', 'B']
    assert [row['destination'] for row in missed['arrivals']] == ['A']
    assert missed['dispatches'] == 2 and missed['dispatch_coverage'] == 'gap'
    assert missed['counts'] is None and missed['destinations'] is None
    print('Independent B dispatch observed before refusal; no false zero or complete coverage')

# No instrumentation or Python replay client. Receiver evidence is not proof
# that *all* transmissions were visible.
with replay() as direct:
    with socket.socket() as unavailable:
        unavailable.bind(('127.0.0.1', 0))
        try:
            urlopen(f'http://127.0.0.1:{unavailable.getsockname()[1]}/changes',
                    json.dumps(delivery).encode(), timeout=2)
        except URLError as exc:
            assert isinstance(exc.reason, ConnectionRefusedError)
        else:
            raise AssertionError('unexpected connection')
    unseen = direct.control('observe')
    assert unseen['counts'] is None and unseen['dispatch_coverage'] == 'unwitnessed'
    direct.control('scope', write=True)
    with urlopen(direct.url + '/changes', json.dumps(delivery).encode(), timeout=2) as response:
        assert json.load(response) == {'revision': 8}
    received = direct.control('observe')
    assert received['receiver_counts'] == [1, 1, 1] and received['dispatch_coverage'] == 'unwitnessed'
    assert received['effects'][0]['revision'] == 8
    print('Plain HTTP: refused dispatch inconclusive; confirmed receiver observations preserved')
