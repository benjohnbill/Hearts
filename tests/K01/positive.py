import json
import secrets

from jsonschema import Draft202012Validator

from checks import authority, check_http, core, delivery, examples, now, request, schema, target
from contracts.core import encode
from old_client import read_v1
from tests.receiver.client_api import ClientAPI
from tests.receiver.external_sink import ExternalSink
Draft202012Validator.check_schema(schema)

proposal = json.loads(encode('H03', examples['H03']))
assert proposal['decision'] == 'notify_now' and proposal['proposal_revision'] == 1
assert proposal['change']['after']['start'] == '2027-01-12T16:00:00+09:00'
assert 'task_id' not in proposal

response = json.loads(encode('H04', examples['H04']))
assert response['response'] == 'approve' and response['respondent_id'] == 'demo-user'
assert response['proposal_id'] == proposal['proposal_id']

approval = json.loads(encode('H06', examples['H06']))
assert approval['change'] == proposal['change'] and approval['intent'] == 'single_total'
assert approval['operation_key'] == 'move-42' and approval['operation_revision'] == 1
assert json.loads(encode('H06', dict(approval, intent='explicit_additional',
                                      operation_key='extra-42')))['operation_key'] == 'extra-42'

history = [json.loads(encode('H07', examples[key])) for key in ('terminal', 'H07', 'complete')]
assert [(row['attempt_id'], row['state_revision'], row['state']) for row in history] == [
    ('t1', 7, 'not_applied'), ('t2', 8, 'pending'), ('t2', 9, 'succeeded')]

card = '/v1/proposals/p42'
with ClientAPI(now, authority) as api:
    api.publish(proposal)
    status, current = request(api.url, card)
    assert status == 200 and current['missing_permissions'] == ['calendar.write']
    assert read_v1(json.dumps(current).encode()) == ('p42', 1, 'notify_now')
    status, receipt = request(api.url, card + '/responses', response)
    assert status == 200 and receipt == {'response_id': 'r42', 'outcome': 'received'}
    assert [(r.method, r.path, r.status, r.response_id) for r in api.requests] == [
        ('GET', card, 200, None), ('POST', card + '/responses', 200, 'r42')]

    assert request(api.url, card + '/responses', response)[1]['outcome'] == 'duplicate'
    for row in history:
        api.publish(row)
    step = '/v1/tasks/work-42/steps/move'
    assert request(api.url, step, session='phone-1')[1]['state_revision'] == 9
    assert request(api.url, step + '/history') == (200, history)
    assert request(api.url, '/v1/tasks/work-42/stop', examples['stop']) == (200, {'outcome': 'received'})
    assert request(api.url, step)[1]['state'] == 'succeeded'  # stop is not retroactive

with ClientAPI(now, authority) as api, ExternalSink(now) as sink:
    sink.seed(*target, 7, proposal['change']['before'])
    assert api.url != sink.url
    assert request(sink.url, '/attempts', delivery)[0] == 200
    assert sink.counts() == (1, 0, 0)
    assert request(sink.url, '/changes', delivery) == (200, {'revision': 8})
    assert sink.counts() == (1, 1, 1)
    assert sink.state(*target) == (8, {'marker': 'new'})
    assert sink.effects[0].attempt_id == 'send-1'
    assert sink.effects[0].at == now and api.requests == []

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    api.publish(approval)
    status, decision = request(api.url, step + '/approval')
    assert status == 200 and decision['approval_id'] == 'a42'
    assert read_v1(json.dumps(decision).encode()) == ('move-42', 1, 'single_total')

with ClientAPI(now, authority) as api:
    api.publish(dict(proposal, grant=dict(proposal['grant'], caption='권한'),
                     change=dict(proposal['change'], display_hint='compact')))
    api.publish(approval)
    assert request(api.url, card)[1]['change']['after']['end'] == '2027-01-12T17:00:00+09:00'
    assert request(api.url, step + '/approval')[0] == 200
    assert request(api.url, card + '/responses', response)[0] == 200

with ClientAPI(now, authority) as api:
    suppression = {k: v for k, v in proposal.items() if k not in ('proposal_id', 'proposal_revision', 'change')}
    suppression['decision'] = 'suppress'
    api.publish(suppression)
    assert read_v1(encode('H03', suppression)) == (None, None, 'suppress')
    assert request(api.url, card)[0] == 404
    assert request(api.url, card + '/responses', response)[0] == 404

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    response_with_metadata = dict(response, change={'account_id': 'demo-personal'}, evidence=['caption'])
    assert request(api.url, card + '/responses', response_with_metadata) == (200, receipt)
    assert request(api.url, card + '/responses', response)[1]['outcome'] == 'duplicate'

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    reject = dict(response, response='reject_once')
    assert request(api.url, card + '/responses', reject) == (200, receipt)
    assert request(api.url, card + '/responses', reject) == (200, {'response_id': 'r42', 'outcome': 'duplicate'})
    assert request(api.url, card)[0] == 409

native, web = secrets.token_urlsafe(), secrets.token_urlsafe()
with ClientAPI(now, authority, credentials={native: 'phone-1', web: 'phone-1'}) as api:
    api.publish(history[-1])
    for header, cookie in ((native, None), (None, web), (native, web)):
        assert request(api.url, step, session=header, cookie=cookie) == (
            200, dict(history[-1], device_session='phone-1'))
    stop = dict(examples['stop'], device_session='phone-1')
    assert request(api.url, '/v1/tasks/work-42/stop', stop, native) == (200, {'outcome': 'received'})

stop_examples = json.loads((core / 'stop.json').read_text())
for name in ('intake', 'recorded', 'replay'):
    result = json.loads(encode('StopResponse', stop_examples[name]))
    check_http('/v1/tasks/work-42/stop', 'post', examples['stop'], 200, result)
    assert result['outcome'] in ('received', 'duplicate')  # 1.1 receiver contract
    if name != 'intake':
        assert result['confirmation']['scope'] == {'task_id': 'work-42'}
        assert result['confirmation']['recorded_at'] == '2027-01-11T11:02:00+09:00'

with ClientAPI(now, authority, credentials={web: 'web-1'}) as api:
    api.publish(history[-1])
    assert request(api.url, step, session=None, cookie=f'"{web}"') == (200, history[-1])
