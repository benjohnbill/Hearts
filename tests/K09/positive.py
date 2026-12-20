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
with ClientAPI(now, authority) as api, Receiver(api.publish) as incoming:
    send(incoming, 'Delivery', handoffs.encode('Delivery', dict(delivery, contract_version='1.2.0',
                                                               new_hint=True)), 200, 'phone-1')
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
    reject = dict(examples['H04'], response='reject_once')
    assert get(api.url, '/v1/proposals/p42/responses', reject)[0] == 200
    assert get(api.url, '/v1/proposals/p42', session='phone-1')[0] == 409

with Receiver() as api:
    for name in routes:
        row = dict(accepted[name], contract_version='1.2.0')
        if name not in ('H10', 'DesktopObservation'):  # Only allowlisted metadata here.
            row['optional_hint'] = True
        core.validate('Envelope', row)
        send(api, name, handoffs.encode(name, row), 200, row['device_session'])
    assert api.accepted == list(routes)

task_query = dict(request, task_id='work-42')
del task_query['opportunity_id']
with Receiver() as api:
    send(api, 'H02', handoffs.encode('H02', task_query), 200)
    assert api.accepted == ['H02']

permitted = []
with Receiver(permitted.append) as api:
    send(api, 'H08', handoffs.encode('H08', accepted['restrictedResult']), 200)
    verdict, = permitted
    assert verdict['verdict'] == 'verified' and verdict['request_outcome'] == 'unknown'
    assert 'receipt_ref' not in verdict and 'observation' not in verdict

# Apply a completed occurrence read to the Evidence reply using only what
# arrived at the B boundary. A source revision, not an announcement, supplies it.
received = []
with Receiver(received.append) as api:
    send(api, 'H01', handoffs.encode('H01', accepted['H01']), 200)
    read, = received
    state = {key: read[key] for key in ('owner_id', 'account_id', 'source_ref', 'source_revision',
                                        'read_id', 'observed_at', 'values')}
    evidence = dict(reply, observed_states=[state], applied_read_ids=['m1', read['read_id']])
    send(api, 'H02Reply', handoffs.encode('H02Reply', evidence), 200)
    actual = received[1]['observed_states'][0]
    assert actual['values'] == examples['H03']['change']['before']
    assert actual['observed_at'] == '2027-01-11T11:01:00+09:00' and actual['read_id'] == 'e1'

# D can independently establish all four findings on a later revision.
supported = dict(accepted['restrictedResult'], state_revision=3, request_outcome='applied',
                 actor_evidence={'actor_id': 'career', 'evidence_id': 'execution-event'},
                 effect_count_evidence={'count': 1, 'evidence_id': 'history-event'}, unknown_reasons={})
findings = []
with Receiver(findings.append) as api:
    send(api, 'H08', handoffs.encode('H08', supported), 200)
    final, = findings
    assert (final['request_outcome'], final['actor_evidence']['actor_id'],
            final['effect_count_evidence']['count']) == ('applied', 'career', 1)
    assert 'receipt_ref' not in final

# A partial read carries exactly the permitted, typed fields that were read.
projected = []
with Receiver(projected.append) as api:
    partial = dict(accepted['H01'], fields_read=['start'], values={'start': '2027-01-12T17:00:00+09:00'})
    send(api, 'H01', handoffs.encode('H01', partial), 200)
    assert projected[0]['values'] == {'start': '2027-01-12T17:00:00+09:00'}

# Forward the permitted Observed state, never unknown sender metadata.
results = []
with Receiver(results.append) as api:
    extended = dict(result, contract_version='1.2.0',
                    observation=dict(result['observation'], optional_hint=True))
    send(api, 'H08', handoffs.encode('H08', extended), 200)
    assert results[0]['observation'] == result['observation']

mail = accepted['mailRead']
with Receiver() as api:
    send(api, 'H01', handoffs.encode('H01', mail), 200)
    assert api.accepted == ['H01']
    raw = dict(mail, contract_version='1.1.0', required_extensions=[], fields_read=['body'],
               values={'body': 'synthetic raw text'})
    core.validate('Envelope', raw)
    send(api, 'H01', handoffs.encode('H01', raw), 200)

zone_only = dict(mail, fields_read=['headers'], values={'headers': {'author_zone': 'Asia/Seoul'}},
                 grant=dict(mail['grant'], allowed_fields=['headers.author_zone']))
header_only = dict(mail, fields_read=['headers'], values={'headers': mail['values']['headers']},
                   grant=dict(mail['grant'], allowed_fields=['headers']))
partial = []
with Receiver(partial.append) as api:
    for row in (zone_only, header_only):
        send(api, 'H01', handoffs.encode('H01', row), 200)
    assert partial[0]['values'] == {'headers': {'author_zone': 'Asia/Seoul'}}
    assert 'body' not in partial[1]['values']

calendar = accepted['calendarRead']
recurring = dict(calendar, values=dict(calendar['values'], attendees=['guest-a'], attendees_complete=False,
                 recurrence={'series_id': 'series-a', 'original_start': '2027-01-12T14:00:00+09:00'}))
unknown = dict(calendar, fields_read=['start'], values={'start': calendar['values']['start']})
conditions = []
with Receiver(conditions.append) as api:
    for event in (calendar, recurring, unknown):
        send(api, 'H01', handoffs.encode('H01', event), 200)
    first, second, third = [item['values'] for item in conditions]
    assert first['attendees'] == [] and first['attendees_complete'] and first['recurrence'] is None
    assert second['recurrence']['series_id'] == 'series-a' and not second['attendees_complete']
    assert 'recurrence' not in third and 'attendees' not in third and 'time_zone' not in third

# Exercise the same values after B applies two distinct reads. A correction
# changes the Claim, not the Observed state or a guessed end time.
source_reply = accepted['sourceReply']
mixed = dict(source_reply, claims=accepted['H02Reply']['claims'])
received = []
with Receiver(received.append) as api:
    send(api, 'H02Reply', json.dumps(mixed).encode(), 200)
    send(api, 'H02Reply', handoffs.encode('H02Reply', mixed), 200)
    assert len(received) == 2
    for row in received:
        assert row['applied_read_ids'] == ['m1', 'e1']
        assert row['claims'][0]['values'] == {'start': '2027-01-12T16:00:00+09:00'}
        assert row['observed_states'][0]['values'] == calendar['values']
correction = dict(mail, source_ref='mail-3', source_revision=3, read_id='m2',
                  values=dict(mail['values'], body={'start': '2027-01-12T17:00:00+09:00', 'corrects': 'mail-2'}))
for message in (mail, correction):
    delivered = []
    with Receiver(delivered.append) as api:
        for row in (message, calendar):
            send(api, 'H01', handoffs.encode('H01', row), 200)
        announcement, observed = delivered
        provenance = {key: announcement[key] for key in ('owner_id', 'account_id', 'source_ref', 'source_revision')}
        evidence = dict(source_reply, required_read_ids=[message['read_id'], calendar['read_id']],
                        applied_read_ids=[announcement['read_id'], observed['read_id']],
                        claims=[dict(source_reply['claims'][0], provenance=provenance, values=announcement['values'])],
                        observed_states=[dict(source_reply['observed_states'][0], values=observed['values'])])
        send(api, 'H02Reply', handoffs.encode('H02Reply', evidence), 200)
        claim = delivered[-1]['claims'][0]['values']
        assert claim['headers']['invite'] == observed['source_ref']
        assert claim['headers']['author_zone'] == 'Asia/Seoul'
        assert claim['body'] == message['values']['body'] and 'end' not in claim['body']
        assert delivered[-1]['observed_states'][0]['values'] == calendar['values']

# A narrow projection stays narrow when handed off as Evidence.
partial_claim = dict(source_reply['claims'][0], values=zone_only['values'])
zoned = dict(source_reply, grant=zone_only['grant'], claims=[partial_claim],
             observed_states=[], applied_read_ids=['m1'], evidence_ids=['mail-reference'])
with Receiver(partial.append) as api:
    send(api, 'H02Reply', handoffs.encode('H02Reply', zoned), 200)
    assert partial[-1]['claims'][0]['values'] == {'headers': {'author_zone': 'Asia/Seoul'}}

print('Synthetic handoffs received:', responses_checked[200], 'routes:', len(routes))
