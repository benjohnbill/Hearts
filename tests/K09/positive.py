import json
from pathlib import Path

from contracts import core, handoffs
from tests.receiver.client_api import ClientAPI
from wire import Receiver, authority, now, read_v1, responses_checked, routes, send
from checks import examples, request as get

accepted = json.loads(Path('contracts/handoffs/accepted.json').read_text())
observation = json.loads(handoffs.encode('H01', accepted['H01']))
core.validate('Envelope', observation)
assert observation['read_id'] == 'e1' and observation['fields_read'] == ['start', 'end']

request = json.loads(handoffs.encode('H02', accepted['H02']))
reply = json.loads(handoffs.encode('H02Reply', accepted['H02Reply']))
assert request['opportunity_id'] == 'o42' and 'task_id' not in request
assert reply['claims'][0]['speaker'] == 'issuer' and reply['observed_states'][0]['read_id'] == 'e1'
assert reply['applied_read_ids'] == ['m1', 'e1']

plan = json.loads(handoffs.encode('H05', accepted['H05']))
first, change = plan['steps']
core.validate('Operation', first)
core.validate('Operation', change)
assert change['operation_key'] == 'move-42' and change['depends_on'] == ['check']

# References may point forward; independent branches are not a cycle.
other = dict(first, step_id='compare', operation_key='compare-42')
handoffs.validate('H05', dict(plan, steps=[change, other, first]))

result = json.loads(handoffs.encode('H08', accepted['H08']))
assert result['attempt_id'] == 't2' and result['state_revision'] == 9
assert result['verdict'] == 'verified' and result['request_outcome'] == 'unknown'
assert result['actor_evidence'] is None and result['effect_count_evidence'] is None
unsent = json.loads(handoffs.encode('H08', accepted['beforeDispatch']))
assert unsent['attempt_id'] is None and unsent['request_outcome'] == 'not_started'

notice = json.loads(handoffs.encode('H09', accepted['H09']))
assert notice['change'] == 'revoke' and notice['invalidated_evidence_ids'] == ['event-reference']

trace = json.loads(handoffs.encode('H10', accepted['H10']))
assert trace['cost'] is None and trace['ended_at'] is None

for key, platform in [('DesktopObservation', 'windows'), ('macOS', 'macos')]:
    observation = json.loads(handoffs.encode('DesktopObservation', accepted[key]))
    assert observation['desktop']['platform'] == platform
    assert observation['desktop']['attachment_missing'] is True

delivery = json.loads(handoffs.encode('Delivery', accepted['Delivery']))
core.validate('H03', delivery)
assert list(delivery['wake']) == ['reference'] and delivery['device_session'] == 'phone-1'

with Receiver() as api:
    for name in routes:
        row = accepted[name]
        wire = handoffs.encode(name, row)
        send(api, name, wire, 200, row['device_session'])
        if name == 'Delivery':
            assert read_v1(wire) == ('p42', 1, 'notify_now')
    assert api.accepted == list(routes)

with Receiver() as api:
    send(api, 'DesktopObservation', handoffs.encode('DesktopObservation', accepted['macOS']), 200)
    send(api, 'H08', handoffs.encode('H08', unsent), 200)
    assert api.accepted == ['DesktopObservation', 'H08']

# Compatible v1 additions survive the current wire contract. The original
# K01 client can still fetch the decision and see the same approved operation.
with ClientAPI(now, authority) as api:
    api.publish(dict(delivery, contract_version='1.2.0', new_hint=True))
    api.publish(examples['H06'])
    api.publish(examples['complete'])
    status, current = get(api.url, '/v1/proposals/p42', session='phone-1')
    assert status == 200 and read_v1(json.dumps(current).encode()) == ('p42', 1, 'notify_now')
    status, approved = get(api.url, '/v1/tasks/work-42/steps/move/approval')
    assert status == 200 and read_v1(json.dumps(approved).encode()) == (
        change['operation_key'], change['operation_revision'], change['intent'])
    status, progress = get(api.url, '/v1/tasks/work-42/steps/move')
    assert status == 200 and read_v1(json.dumps(progress).encode()) == (
        result['task_id'], result['step_id'], result['state_revision'], 'succeeded')
    assert progress['attempt_id'] == result['attempt_id']

with Receiver() as api:
    for name in routes:
        row = dict(accepted[name], contract_version='1.2.0')
        if name != 'H10':  # Trace is closed to unclassified data.
            row['optional_hint'] = True
        core.validate('Envelope', row)
        send(api, name, handoffs.encode(name, row), 200, row['device_session'])
    assert api.accepted == list(routes)

task_query = dict(request, task_id='work-42')
del task_query['opportunity_id']
with Receiver() as api:
    send(api, 'H02', handoffs.encode('H02', task_query), 200)
    assert api.accepted == ['H02']

print('Synthetic handoffs received:', responses_checked[200], 'routes:', len(routes))
