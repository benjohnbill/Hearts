import json
from datetime import datetime
from pathlib import Path

from inside import verify
from tests.receiver.client_api import ClientAPI
from tests.replay import replay, request


with replay(witnessed=True) as run:
    context = request(run.url, '/context')
    assert context == {
        'now': '2027-01-11T10:10:00+09:00', 'time_zone': 'Asia/Seoul',
        'user': 'demo-user', 'meeting_until': '2027-01-11T11:00:00+09:00',
        'account_id': 'demo-personal', 'scope': 'synthetic_read_and_propose_only',
    }
    mail = request(run.url, '/mail?fields=headers,body')
    notice, = mail['items']
    assert (notice['source_ref'], notice['source_revision']) == ('mail-2', 2)
    assert notice['headers']['invite'] == 'demo-calendar/cal-42'
    assert '16:00' not in str(notice['headers'])
    assert notice['body'] == {'start': '2027-01-12T16:00:00+09:00'}
    event = request(run.url, '/calendar')
    assert event['source_ref'] == 'demo-calendar/cal-42' and event['source_revision'] == 7
    assert event['account_id'] == 'demo-personal' and event['time_zone'] == 'Asia/Seoul'
    assert event['values'] == {'start': '2027-01-12T14:00:00+09:00', 'end': '2027-01-12T15:00:00+09:00'}
    assert event['attendees'] == [] and event['recurrence'] is None
    assert mail['read_id'] == 'm0' and event['read_id'] == 'e0'
    assert event['observed_at'] == mail['observed_at'] == context['now']
    print('Compose: reference clock and two independent source reads')

    run.control('advance', seconds=3060)
    now = request(run.url, '/context')['now']
    assert now == '2027-01-11T11:01:00+09:00'
    examples = json.loads(Path('contracts/core/accepted.json').read_text())
    authority = json.loads(Path('contracts/core/authority.json').read_text())
    with ClientAPI(datetime.fromisoformat(now), authority) as api:
        api.publish(examples['H03'])
        api.publish(examples['H06'])
        approval = request(api.url, '/v1/tasks/work-42/steps/move/approval', session='web-1')
    run.control('scope', write=True)
    change = approval['change']
    delivery = dict(account_id=change['account_id'], target=change['target'],
                    operation_key=approval['operation_key'], attempt_id='send-1',
                    expected_revision=change['target_revision'], value=change['after'])
    assert request(run.url, '/changes', delivery) == {'revision': 8}
    updated = request(run.url, '/calendar')
    assert updated['source_revision'] == 8 and updated['read_id'] == 'e1'
    assert updated['values'] == {'start': '2027-01-12T16:00:00+09:00', 'end': '2027-01-12T17:00:00+09:00'}
    history = run.control('observe')
    assert history['counts'] == [1, 1, 1]
    for stage in ('attempts', 'arrivals', 'effects'):
        record, = history[stage]
        assert record['at'] == now and record['attempt_id'] == 'send-1'
        assert record['target'] == 'demo-calendar/cal-42' and record['account_id'] == 'demo-personal'
    effect, = history['effects']
    assert effect['before'] == event['values'] and effect['value'] == updated['values']
    assert (effect['expected_revision'], effect['revision']) == (7, 8)
    print('K01 approval and conditional write: 1 attempt, 1 arrival, 1 observed effect')
    run.control('reset')
    assert request(run.url, '/context') == context
    assert request(run.url, '/calendar') == event
    assert request(run.url, '/mail?fields=headers,body') == mail
    assert run.control('observe')['counts'] == [0, 0, 0]
    print('In-process reset: clock, grants, sources and independent history restored')

    run.control('user_edit', attendees=['guest-1'], recurrence={
        'series_id': 'series-1', 'original_start': '2027-01-12T14:00:00+09:00'})
    instance = request(run.url, '/calendar?target=demo-calendar/cal-42')
    assert instance['recurrence'] == {'series_id': 'series-1', 'original_start': '2027-01-12T14:00:00+09:00'}
    assert instance['attendees_complete'] and instance['attendees'] == ['guest-1']
    sibling = '/calendar?target=demo-calendar/cal-43'
    other = request(run.url, sibling)
    assert other['source_ref'] == 'demo-calendar/cal-43'
    assert other['recurrence'] == {'series_id': 'series-1', 'original_start': '2027-01-19T14:00:00+09:00'}
    run.control('scope', write=True)
    assert request(run.url, '/changes', dict(delivery, expected_revision=8)) == {'revision': 9}
    changed = request(run.url, '/calendar')
    assert changed['recurrence'] == instance['recurrence'] and changed['values'] == delivery['value']
    unchanged = request(run.url, sibling)
    assert unchanged['source_revision'] == other['source_revision']
    assert unchanged['values'] == {'start': '2027-01-19T14:00:00+09:00', 'end': '2027-01-19T15:00:00+09:00'}
    assert run.control('observe')['counts'] == [1, 1, 1]
    print('Conditional update affects only one occurrence, preserving original identity and sibling')

    sibling_write = dict(delivery, target=other['source_ref'], attempt_id='send-2',
                         operation_key='move-43', expected_revision=other['source_revision'],
                         value={'start': '2027-01-19T16:00:00+09:00', 'end': '2027-01-19T17:00:00+09:00'})
    assert request(run.url, '/changes', sibling_write) == {'revision': 2}
    assert request(run.url, sibling)['values'] == sibling_write['value']
    assert request(run.url, '/calendar')['source_revision'] == 9
    assert request(run.url, '/proof?attempt_id=send-2') == {}
    findings = ['outcome', 'actor', 'effect_count']
    run.control('reveal', attempt_id='send-2', findings=findings)
    assert request(run.url, '/proof?attempt_id=send-2') == {
        'outcome': 'applied', 'actor': 'career', 'effect_count': 1}
    assert request(run.url, '/proof?attempt_id=send-1') == {}
    run.control('reveal', attempt_id='send-1', findings=findings)
    assert request(run.url, '/proof?attempt_id=send-1')['effect_count'] == 2
    run.control('gap')
    assert 'effect_count' not in request(run.url, '/proof?attempt_id=send-2')
    print('Selective proof counts one sibling change, not the two changes to the first occurrence')

verify(delivery)
