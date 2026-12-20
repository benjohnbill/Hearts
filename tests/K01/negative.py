import json
import secrets
from datetime import timedelta

from jsonschema import ValidationError

from checks import authority, check_http, core, delivery, examples, now, progress_with_fields, request, target
from contracts.core import encode, session_credentials, stop_recorded_at
from old_client import Progress, read_v1
from tests.receiver.client_api import ClientAPI
from tests.receiver.external_sink import ExternalSink


def rejects(kind, record):
    try:
        encode(kind, record)
    except ValidationError:
        return
    raise AssertionError(f'{kind} accepted invalid input')


proposal = examples['H03']
rejects('H03', dict(proposal, decision='defer'))
rejects('H03', dict(proposal, expires_at='2027-02-31T10:00:00+09:00'))

rejected = json.loads((core / 'rejected.json').read_text())
for kind in ('H03', 'H04', 'H06', 'H07'):
    record = examples[kind]
    additive = dict(record, contract_version='1.2.0', optional_caption='추가')
    assert read_v1(encode(kind, additive)) == read_v1(encode(kind, record))
    for invalid in (rejected[kind], dict(record, required_extensions=['future.operation']),
                    dict(record, contract_version='2.0.0')):
        rejects(kind, invalid)
        try:
            read_v1(json.dumps(invalid).encode())
        except ValueError:
            continue
        raise AssertionError(f'old client accepted unsupported {kind}')

for key in ('operation_key', 'operation_revision', 'intent'):
    missing = examples['H06'].copy()
    del missing[key]
    rejects('H06', missing)

card = '/v1/proposals/p42'
submit = card + '/responses'
answer = examples['H04']
with ClientAPI(now, authority) as api:
    api.publish(proposal)
    for invalid in (rejected['H04'], rejected['incompatible'], dict(answer, required_extensions=['future'])):
        assert request(api.url, submit, invalid) == (422, {'code': 'invalid_contract'})
    for field in ('owner_id', 'agent_id', 'respondent_id', 'requester_id', 'device_session'):
        assert request(api.url, submit, dict(answer, **{field: 'unknown'}))[0] == 403
    assert request(api.url, card, session='unknown')[0] == 403
    assert request(api.url, submit, dict(answer, grant=dict(answer['grant'], purpose='share')))[0] == 403
    assert request(api.url, submit, dict(answer, proposal_id='other'))[0] == 409
    api.publish(examples['corrected'])
    api.publish(proposal)  # delayed duplicate
    current = request(api.url, card)[1]
    assert current['change']['after'] == {'start': '2027-01-12T17:00:00+09:00', 'end': None}
    assert current['questions'] == ['종료 시각은 언제인가요?']
    assert request(api.url, submit, answer) == (409, {'code': 'stale_revision'})
    assert request(api.url, submit, dict(answer, proposal_revision=2))[0] == 409
    assert not any(r.status == 200 and r.method == 'POST' for r in api.requests)

step = '/v1/tasks/work-42/steps/move'
first, pending, complete = [examples[key] for key in ('terminal', 'H07', 'complete')]
with ClientAPI(now, authority) as api:
    for row in (pending, first, complete, pending):
        api.publish(row)
    assert request(api.url, step)[1]['state_revision'] == 9
    for updates in ((pending, first, complete, pending), (first, complete),
                    (first, pending, dict(pending, state='stopped'))):
        start = len(api.requests)
        client = Progress(api.url)
        for row in updates:
            client.deliver(row)
        assert client.current['state'] == 'succeeded'
        assert client.history[7]['attempt_id'] == 't1' and client.history[9]['attempt_id'] == 't2'
        if updates[0] is first:
            assert {r.path for r in api.requests[start:]} == {step, step + '/history'}
    assert all(r.method == 'GET' for r in api.requests)

sink = ExternalSink(now)
assert sink.counts() is None  # no observation window yet
with sink:
    sink.seed(*target, 8, {'marker': 'unchanged'})
    assert request(sink.url, '/attempts', delivery)[0] == 200
    assert request(sink.url, '/changes', delivery)[0] == 412
    assert sink.counts() == (1, 1, 0) and sink.state(*target) == (8, {'marker': 'unchanged'})
    assert request(sink.url, '/history')[0] == 404
    assert request(sink.url, '/changes', dict(delivery, target=[]))[0] == 422
    assert sink.counts() is None  # malformed event, not proof of no effects

approval_path = step + '/approval'
for replacement in (examples['corrected'], dict(proposal, proposal_revision=2,
                                                change=dict(proposal['change'], target_revision=8))):
    with ClientAPI(now, authority) as api:
        api.publish(proposal)
        api.publish(examples['H06'])
        api.publish(replacement)
        assert request(api.url, approval_path) == (409, {'code': 'stale_revision'})
        assert request(api.url, card)[0] == 200  # the allowed read survives

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    api.publish(examples['H06'])
    api.now = now + timedelta(minutes=9)
    assert request(api.url, approval_path)[0] == 409

with ClientAPI(now, authority) as api:
    for kind in ('H03', 'H06', 'H07'):
        for invalid in (rejected[kind], dict(examples[kind], required_extensions=['future']),
                        dict(examples[kind], contract_version='2.0.0')):
            try:
                api.publish(invalid)
            except ValidationError:
                continue
            raise AssertionError(f'receiver accepted invalid {kind}')
    api.publish(proposal)
    assert request(api.url, submit, dict(answer, contract_version='1.0.0', caption='선택'))[0] == 200
    assert request(api.url, submit, dict(answer, response_id='other'))[1]['outcome'] == 'duplicate'

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    for change in ({'response': 'edit'}, {'response': 'block_topic'},
                   {'response': 'edit', 'correction': {'auth_code': 'not-a-code'}}):
        assert request(api.url, submit, dict(answer, **change))[0] == 422
    assert request(api.url, submit, dict(answer, response='reject_once'))[0] == 200
    assert request(api.url, submit, dict(answer, response_id='on-mobile'))[0] == 409

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    assert request(api.url, submit, dict(answer, grant=examples['H06']['grant']))[0] == 403
    bad_source = dict(proposal['evidence'][0], account_id='other')
    try:
        api.publish(dict(proposal, evidence=[bad_source]))
    except PermissionError:
        pass
    else:
        raise AssertionError('cross-account evidence admitted')
    api.now = now + timedelta(days=1)
    assert request(api.url, card)[0] == 404
    assert request(api.url, submit, answer)[0] != 200

for kind, path in [('H03', card), ('H06', approval_path)]:
    for side in ('before', 'after'):
        with ClientAPI(now, authority) as api:
            record = examples[kind]
            change = record['change']
            ungranted = {**change, side: dict(change[side], location='ungranted')}
            try:
                api.publish(dict(record, change=ungranted))
            except PermissionError:
                assert request(api.url, path)[0] == 404
            else:
                raise AssertionError(f'{kind} exposed an ungranted {side} field')

for closed_by in ('deadline', 'reject_once'):
    with ClientAPI(now, authority) as api:
        api.publish(dict(proposal, expires_at=(now + timedelta(minutes=1)).isoformat()))
        api.publish(examples['H06'])
        assert request(api.url, approval_path)[0] == 200
        if closed_by == 'deadline':
            api.now += timedelta(minutes=1)
        else:
            assert request(api.url, submit, dict(answer, response='reject_once'))[0] == 200
        assert request(api.url, submit, dict(answer, response_id='retry'))[0] == 409
        assert request(api.url, approval_path)[0] == 409
        assert request(api.url, card)[0] == 409

future = dict(pending, state_revision=10, state='future_state')
rejects('H07', future)
with ClientAPI(now, authority) as api:
    api.publish(complete)
    try:
        api.publish(future)
    except ValidationError:
        assert request(api.url, step)[1]['state'] == 'succeeded'
    else:
        raise AssertionError('unknown progress replaced the current state')
    client = Progress(api.url)
    client.deliver(complete)
    try:
        client.deliver(future)
    except ValueError:
        assert client.current['state_revision'] == 9
    else:
        raise AssertionError('old client advanced to an unsupported state')

observer = ExternalSink(now)
with observer:
    observer.seed(*target, 7, {'marker': 'old'})
    assert request(observer.url, '/changes', delivery)[0] == 200
    assert observer.counts() is None
    assert observer.state(*target) == (8, {'marker': 'new'})
    assert [effect.attempt_id for effect in observer.effects] == ['send-1']

with observer:
    assert observer.counts() == (0, 0, 0)
    assert request(observer.url, '/attempts', delivery)[0] == 200
    assert observer.counts() == (1, 0, 0)

with observer:
    observer.seed(*target, 7, {'marker': 'old'})
    assert request(observer.url, '/attempts', dict(delivery, operation_key='other'))[0] == 200
    assert request(observer.url, '/changes', delivery)[0] == 200
    assert observer.counts() is None
    assert len(observer.effects) == 1

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    api.publish(dict(proposal, proposal_revision=2, decision='suppress'))
    api.publish(dict(examples['H06'], proposal_revision=2))
    assert request(api.url, card)[0] == 409
    assert request(api.url, submit, dict(answer, proposal_revision=2))[0] == 409
    assert request(api.url, approval_path)[0] == 409

with ClientAPI(now, authority) as api:
    api.publish(proposal)
    later = dict(answer, response='later', wake_at='2027-01-11T12:00:00+09:00')
    assert request(api.url, submit, later)[1]['outcome'] == 'received'
    for changed in (answer, dict(later, wake_at='2027-01-11T14:00:00+09:00'),
                    dict(later, scope='another'), dict(later, response_id='new')):
        assert request(api.url, submit, changed)[0] == 409
    for changed in (dict(later, respondent_id='other'), dict(later, grant=examples['H06']['grant'])):
        assert request(api.url, submit, changed)[0] == 403
    assert request(api.url, submit, later, session='unknown')[0] == 403
    assert request(api.url, submit, later)[1]['outcome'] == 'duplicate'
    assert request(api.url, card)[0] == 409

native, web = secrets.token_urlsafe(), secrets.token_urlsafe()
credentials = {native: 'phone-1', web: 'web-1', 'phone-1': 'web-1', '': 'web-1'}
with ClientAPI(now, authority, credentials=credentials) as api:
    api.publish(complete)
    for header, cookie in ((None, None), ('unknown', None), (native, web), (native, 'unknown'),
                           ('unknown', native), ('phone-1', None), (None, 'phone-1'), ('', None)):
        assert request(api.url, step, session=header, cookie=cookie) == (403, {'code': 'not_permitted'})
    assert request(api.url, '/v1/tasks/work-42/stop', examples['stop'], native)[0] == 403

    assert api.receive('GET', step, 'phone-1', None)[0] == 403
    assert api.receive('GET', step, native, None)[1]['device_session'] == 'phone-1'

records = json.loads((core / 'stop.json').read_text())
assert stop_recorded_at(records['intake'], 'work-42') is None
assert stop_recorded_at(records['recorded'], 'different-task') is None
assert stop_recorded_at(records['recorded'], 'work-42') == now
assert stop_recorded_at(records['replay'], 'work-42') == now
for invalid in ({'scope': {'task_id': 'work-42'}}, {'recorded_at': now.isoformat()},
                {'scope': {}, 'recorded_at': now.isoformat()},
                {'scope': {'task_id': 'work-42'}, 'recorded_at': 'not-a-time'}):
    rejects('StopResponse', dict(records['intake'], confirmation=invalid))
    if 'recorded_at' not in invalid or 'scope' not in invalid or not invalid['scope']:
        try:
            check_http('/v1/tasks/work-42/stop', 'post', examples['stop'], 200,
                       dict(records['intake'], confirmation=invalid))
        except ValidationError:
            continue
        raise AssertionError('stop route accepted an incomplete confirmation')

with ClientAPI(now, authority, credentials={web: 'web-1', native: 'phone-1'}) as api:
    api.publish(complete)
    for left, right in ((native, web), (web, native), ('unknown', web), (web, ''), (web, web)):
        a, b = f'hearts_session={left}', f'hearts_session="{right}"'
        expected = (200, complete) if left == right else (403, {'code': 'not_permitted'})
        for fields in ([('Cookie', a + '; ' + b)], [('Cookie', a), ('Cookie', b)],
                       [('X-Device-Session', left), ('X-Device-Session', right)]):
            assert progress_with_fields(api.url, step, fields) == expected
        assert session_credentials([], [a + '; ' + b]) == (left, right)
    assert session_credentials([], ['hearts_session="unterminated']) == ('',)
    assert session_credentials([], []) == ()
