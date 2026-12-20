import json
from pathlib import Path

from jsonschema import ValidationError

from contracts import handoffs
from wire import Receiver, read_v1, responses_checked, routes, send

rejected = json.loads(Path('contracts/handoffs/rejected.json').read_text())


def must_block(kind, row):
    try:
        handoffs.encode(kind, row)
    except ValidationError:
        return
    raise AssertionError(f'Invalid {kind} accepted')


for name in ('H01', 'H02', 'H02Reply'):
    must_block(name, rejected[name])

accepted = json.loads(Path('contracts/handoffs/accepted.json').read_text())
plan = accepted['H05']
check, move = plan['steps']
must_block('H05', rejected['H05'])
for key in ('operation_key', 'operation_revision', 'intent'):
    for i in range(2):
        steps = [dict(check), dict(move)]
        del steps[i][key]
        must_block('H05', dict(plan, steps=steps))
for invalid in (dict(move, action='unknown'), dict(move, arguments={}),
                dict(move, arguments=dict(move['arguments'], attendees=True))):
    must_block('H05', dict(plan, steps=[check, invalid]))

for steps in ([dict(check, depends_on=['move']), move], [check, check],
              [dict(check, depends_on=['check'])], [move]):
    must_block('H05', dict(plan, steps=steps))

must_block('H08', rejected['H08'])
result = accepted['H08']
for invalid in (dict(result, attempt_id=None), dict(result, unknown_reasons={}),
                dict(result, verified_at=None), dict(result, attempt_id='')):
    must_block('H08', invalid)
without_proof = dict(result)
del without_proof['observation']
must_block('H08', without_proof)

must_block('H09', rejected['H09'])
must_block('H09', dict(accepted['H09'], scope=[]))

must_block('H10', rejected['H10'])
trace = accepted['H10']
for key in ('content', 'link', 'approval', 'auth_screen'):
    must_block('H10', dict(trace, **{key: 'private'}))
for invalid in (dict(trace, trace_id='some-link'), dict(trace, outcome_class='details'),
                dict(trace, grant=dict(trace['grant'], content='private'))):
    must_block('H10', invalid)

must_block('DesktopObservation', rejected['DesktopObservation'])
must_block('Delivery', rejected['Delivery'])
must_block('Delivery', dict(accepted['Delivery'], decision='defer', wake_on='later'))

with Receiver() as api:
    for name in routes:
        row = accepted[name]
        for invalid in (rejected[name], dict(row, contract_version='2.0.0'),
                        dict(row, required_extensions=['unknown'])):
            must_block(name, invalid)
            send(api, name, json.dumps(invalid).encode(), 422, row['device_session'])
        if name != 'Delivery':
            try:
                read_v1(handoffs.encode(name, row))
            except ValueError:
                pass
            else:
                raise AssertionError('K01 reader must refuse unknown handoffs')
    send(api, 'H05', json.dumps(dict(plan, steps=[dict(check, depends_on=['move']), move])).encode(), 422)
    assert not api.accepted

with Receiver() as api:
    for name in routes:
        row = accepted[name]
        send(api, name, handoffs.encode(name, dict(row, requester_id='other')), 403, row['device_session'])
        send(api, name, handoffs.encode(name, row), 403, 'another-session')
    source = accepted['H02']['target']
    foreign = dict(source, account_id='unpermitted')
    desktop = accepted['DesktopObservation']
    event = accepted['H01']
    for kind, invalid in [
        ('H01', dict(event, fields_read=['body'])),
        ('H01', dict(event, consent_version=3)),
        ('H01', dict(event, correction_evidence=[foreign])),
        ('H02', dict(accepted['H02'], target=foreign)),
        ('H02Reply', dict(accepted['H02Reply'], claims=[dict(accepted['H02Reply']['claims'][0],
                                                            provenance=foreign)])),
        ('H05', dict(plan, steps=[check, dict(move, target=foreign)])),
        ('H05', dict(plan, steps=[dict(check, destinations=['unpermitted'])])),
        ('H05', dict(plan, steps=[dict(check, arguments={'fields': ['body']})])),
        ('H08', dict(result, observation=dict(result['observation'], account_id='unpermitted'))),
        ('H09', dict(accepted['H09'], initiator_id='other')),
        ('H09', dict(accepted['H09'], subject=foreign)),
        ('H10', dict(trace, grant=event['grant'])),
        ('DesktopObservation', dict(desktop, desktop=dict(desktop['desktop'], input_id='switched'))),
        ('DesktopObservation', dict(desktop, desktop=dict(desktop['desktop'], window_id='another'))),
        ('H01', dict(event, grant=desktop['grant'])),
        ('Delivery', dict(accepted['Delivery'], device_session='web-1')),
    ]:
        send(api, kind, handoffs.encode(kind, invalid), 403)
    assert api.accepted == []

# Even the old delivery reader must reject incompatible or required additions.
for invalid in [dict(accepted['Delivery'], required_extensions=['unknown']),
                dict(accepted['Delivery'], contract_version='2.0.0')]:
    try:
        read_v1(json.dumps(invalid).encode())
    except ValueError:
        pass
    else:
        raise AssertionError('Unsupported delivery semantics on the old client')

# Desktop information cannot bypass the dedicated checks on an ordinary route.
with Receiver() as api:
    disguised = dict(event, desktop=desktop['desktop'])
    send(api, 'H01', json.dumps(disguised).encode(), 422)
    assert not api.accepted

# A signal alone cannot represent a completed read. Calendar changes need a
# positive interval, not just two parseable timestamps.
must_block('H01', dict(event, kind='signal'))
reversed_times = {'start': move['arguments']['end'], 'end': move['arguments']['start']}
invalid_interval = dict(plan, steps=[check, dict(move, arguments=reversed_times)])
must_block('H05', invalid_interval)
with Receiver() as api:
    send(api, 'H05', json.dumps(invalid_interval).encode(), 422)
    assert api.accepted == []

# Only an advertised handoff can be produced; a schema fragment is not one.
must_block('EvidenceQuery', accepted['H02'])

print('Synthetic denials: scope', responses_checked[403], 'contract', responses_checked[422])
