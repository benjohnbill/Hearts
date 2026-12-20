import json
from pathlib import Path

from jsonschema import ValidationError

from contracts import core, handoffs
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
        ('H01', dict(event, fields_read=['body'], values={'body': 'marker'},
                     grant=dict(event['grant'], allowed_fields=['body']))),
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
        ('H01', dict(event, grant=desktop['grant'], fields_read=['attachment_missing'],
                     values={'attachment_missing': True})),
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

with Receiver() as api:
    for key in ('DesktopObservation', 'macOS'):
        row = accepted[key]
        for invalid in (dict(row, content='marker'), dict(row, grant=dict(row['grant'], content='marker')),
                        dict(row, correction_evidence=[dict(source, content='marker')])):
            send(api, 'DesktopObservation', json.dumps(invalid).encode(), 422)
            must_block('DesktopObservation', invalid)
    assert not api.accepted

notice = accepted['H09']
with Receiver() as api:
    for mismatch in (dict(grant_id='unrelated'), dict(destination='another'), dict(scope=['calendar.write']),
                     dict(subject=dict(notice['subject'], source_ref='different')),
                     dict(invalidated_evidence_ids=['unrelated']), dict(change='delete')):
        send(api, 'H09', handoffs.encode('H09', dict(notice, **mismatch)), 403)
    assert not api.accepted

with Receiver() as api:
    unbound = dict(accepted['Delivery'])
    for field in ('proposal_id', 'proposal_revision', 'change'):
        del unbound[field]
    send(api, 'Delivery', json.dumps(unbound).encode(), 422, 'phone-1')
    must_block('Delivery', unbound)
    assert not api.accepted

restricted = accepted['restrictedResult']
with Receiver() as api:
    send(api, 'H08', json.dumps(without_proof).encode(), 422)
    for leaked in (dict(restricted, receipt_ref='marker'), dict(restricted, observation=result['observation']),
                   dict(restricted, details='marker'),
                   dict(restricted, unknown_reasons=dict(restricted['unknown_reasons'], receipt_ref='marker')),
                   dict(restricted, actor_evidence={'actor_id': 'a', 'evidence_id': 'e', 'receipt_ref': 'marker'})):
        send(api, 'H08', json.dumps(leaked).encode(), 422)
        must_block('H08', leaked)
    send(api, 'H08', handoffs.encode('H08', dict(restricted, attempt_id='other')), 403)
    assert not api.accepted

with Receiver() as api:
    missing = {key: value for key, value in event.items() if key != 'values'}
    for invalid in (missing, dict(event, values={'start': 'partial'}),
                    dict(event, fields_read=['body'], values={'body': 'marker'}),
                    dict(event, values={'start': 'first', 'end': 'last', 'body': 'marker'}),
                    dict(event, kind='signal', fields_read=[], values={'start': 'marker'})):
        send(api, 'H01', json.dumps(invalid).encode(), 422)
        must_block('H01', invalid)
    assert not api.accepted

forwarded = []
with Receiver(forwarded.append) as api:
    downgrade = dict(restricted, receipt_ref='not-disclosable')
    del downgrade['restricted_proof']
    for invalid in (downgrade, dict(restricted, request_outcome='applied'),
                    dict(restricted, actor_evidence={'actor_id': 'career', 'evidence_id': 'unattested'}),
                    dict(restricted, effect_count_evidence={'count': 1, 'evidence_id': 'unattested'}),
                    dict(restricted, verdict='unmet'), dict(restricted, state_revision=4),
                    dict(result, request_outcome='applied'),
                    dict(result, effect_count_evidence={'count': 1, 'evidence_id': 'unattested'}),
                    dict(result, actor_evidence={'actor_id': 'career', 'evidence_id': 'unattested'}),
                    dict(result, verdict='unmet'), dict(result, receipt_ref='not-disclosable')):
        send(api, 'H08', handoffs.encode('H08', invalid), 403)
    assert not forwarded

with Receiver(forwarded.append) as api:
    for value in ({'body': 'marker'}, ['marker'], 'not-a-time', '2027-02-30T17:00:00+09:00'):
        malformed = dict(event, values=dict(event['values'], start=value))
        send(api, 'H01', json.dumps(malformed).encode(), 422)
        must_block('H01', malformed)
    reply = accepted['H02Reply']
    state = dict(reply['observed_states'][0], values={'end': {'body': 'marker'}})
    send(api, 'H02Reply', json.dumps(dict(reply, observed_states=[state])).encode(), 422)
    for source_ref in ('unpermitted', 'mail-2'):
        send(api, 'H01', handoffs.encode('H01', dict(event, source_ref=source_ref)), 403)
    assert not forwarded

with Receiver(forwarded.append) as api:
    state = result['observation']
    for mismatch in (dict(read_id='foreign'), dict(source_revision=7), dict(source_ref='unpermitted'),
                     dict(observed_at='2027-01-11T11:00:00+09:00'),
                     dict(values=dict(state['values'], start='2027-01-12T17:00:00+09:00'))):
        changed = dict(result, observation=dict(state, optional_hint=True, **mismatch))
        send(api, 'H08', handoffs.encode('H08', changed), 403)
    assert not forwarded

mail = accepted['mailRead']
with Receiver() as api:
    for invalid in (dict(mail, contract_version='1.1.0'), dict(mail, required_extensions=[]),
                    dict(mail, required_extensions=['source_fields.v1', 'unknown']),
                    dict(mail, required_extensions=['unknown']), rejected['mailRead']):
        send(api, 'H01', json.dumps(invalid).encode(), 422)
        must_block('H01', invalid)
    assert not api.accepted
try:
    read_v1(handoffs.encode('H01', mail))
except ValueError as exc:
    assert str(exc) == 'unsupported semantics'
else:
    raise AssertionError('old clients must refuse new read semantics')

with Receiver(forwarded.append) as api:
    for allowed, values in [
        (['headers'], mail['values']),
        (['headers.author_zone'], {'headers': mail['values']['headers']}),
        (['body.start'], {'body': 'raw text'}),
        (['body.start'], {'body': dict(mail['values']['body'], corrects='earlier')}),
        (['headers'], {'headers': {'author_zone': 'Asia/Seoul', 'body': 'marker'}}),
        (['headers'], {'headers': {'author_zone': 'Unknown/Zone'}}),
        (['body'], {'body': {'corrects': 'earlier'}}),
    ]:
        invalid = dict(mail, grant=dict(mail['grant'], allowed_fields=allowed),
                       fields_read=list(values), values=values)
        send(api, 'H01', json.dumps(invalid).encode(), 422)
        must_block('H01', invalid)
    send(api, 'H01', handoffs.encode('H01', dict(mail, source_ref='restricted-mail')), 403)
    assert not forwarded

calendar = accepted['calendarRead']
with Receiver(forwarded.append) as api:
    for change in (dict(attendees=[{}]), dict(attendees=['guest', 'guest']), dict(attendees=['']),
                   dict(attendees_complete='true'), dict(time_zone='Unknown/Zone'),
                   dict(recurrence={'series_id': 'series', 'original_start': '2027-01-12'}),
                   dict(recurrence={'series_id': 'series', 'original_start': calendar['values']['start'],
                                    'body': 'marker'})):
        bad = dict(calendar, values=dict(calendar['values'], **change))
        send(api, 'H01', json.dumps(bad).encode(), 422)
        must_block('H01', bad)
    for bad in (rejected['calendarRead'], dict(calendar, required_extensions=[]),
                dict(calendar, fields_read=['start', 'end'])):
        send(api, 'H01', json.dumps(bad).encode(), 422)
    assert not forwarded

source_reply = accepted['sourceReply']
with Receiver(forwarded.append) as api:
    for bad in (rejected['sourceReply'], dict(source_reply, required_extensions=['unknown']),
                dict(source_reply, grant=dict(source_reply['grant'], allowed_fields=['headers']))):
        send(api, 'H02Reply', json.dumps(bad).encode(), 422)
        must_block('H02Reply', bad)
    claim = source_reply['claims'][0]
    swapped = dict(claim, provenance=source_reply['target'])
    send(api, 'H02Reply', handoffs.encode('H02Reply', dict(source_reply, claims=[swapped])), 403)
    legacy = accepted['H02Reply']['claims'][0]
    forbidden = dict(legacy, provenance=dict(legacy['provenance'], source_ref='restricted-mail'))
    send(api, 'H02Reply', handoffs.encode('H02Reply', dict(source_reply, claims=[forbidden])), 403)
    malformed = dict(legacy, values={'start': {'body': 'marker'}})
    send(api, 'H02Reply', json.dumps(dict(source_reply, claims=[malformed])).encode(), 422)
    assert not forwarded
try:
    read_v1(handoffs.encode('H02Reply', source_reply))
except ValueError as exc:
    assert str(exc) == 'unsupported semantics'
else:
    raise AssertionError('old clients must refuse new evidence semantics')

with Receiver(forwarded.append) as api:
    for values in ({'headers': {'subject': 'hidden'}}, {'body': mail['values']['body']}):
        invalid = dict(source_reply, grant=dict(mail['grant'], allowed_fields=['headers.author_zone']),
                       claims=[dict(claim, values=values)], observed_states=[])
        send(api, 'H02Reply', json.dumps(invalid).encode(), 422)
        must_block('H02Reply', invalid)
    for row in (mail, calendar, source_reply):
        try:
            core.validate('Envelope', row)
        except ValidationError:
            pass
        else:
            raise AssertionError('unaware receiver accepted new required semantics')
    assert not forwarded

print('Synthetic denials: scope', responses_checked[403], 'contract', responses_checked[422])
