"""Check identity, competing devices and stale decisions at the HTTP boundary."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server.access.sessions import sign_in
from server.state import now
from tests.C02.fixture import clock, start
from tests.C02.scenarios import forget_mail
from tests.K04.fixture import Client


def repeated_decision(registry, client, path, card, answer, task_id):
    phone, value = sign_in(registry.database, card['owner_id'], now() + timedelta(hours=1))
    headers = [('X-Device-Session', value)]
    mirrored = dict(answer, device_session=phone)
    for identity in ('r1', 'another'):
        body = dict(mirrored, response_id=identity)
        expected = dict(outcome='duplicate', response_id=identity)
        if task_id:
            expected['task_id'] = task_id
        assert client.call(path + '/responses', body, headers=headers, origin=None) == expected
    clock('11:01')
    client.call(path + '/responses', dict(body, responded_at=now().isoformat()),
                headers=headers, origin=None, expected=409)


def competing_devices(registry, client, path, card, reply):
    phone, value = sign_in(registry.database, card['owner_id'], now() + timedelta(hours=1))
    other = client.call(path, headers=[('X-Device-Session', value)], origin=None)
    assert other == dict(card, device_session=phone)
    assert phone != card['device_session']
    submit = path + '/responses'
    client.call(submit, reply('reject_once'), headers=[('X-Device-Session', value)], expected=403)
    actions = [(client.credential, reply('reject_once')),
               (value, reply('later', response_id='r2', device_session=phone,
                             wake_at='2027-01-11T11:05:00+09:00'))]

    def send(action):
        session, data = action
        headers = {'Content-Type': 'application/json', 'X-Device-Session': session}
        req = Request(f'http://127.0.0.1:{client.port}' + submit, json.dumps(data).encode(), headers)
        try:
            response = urlopen(req, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            assert response.headers['Cache-Control'] == 'no-store'
            return response.status, json.load(response)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(send, actions))
    assert sorted(status for status, _ in results) == [200, 409]
    for action, (status, payload) in zip(actions, results):
        if status == 200:
            assert payload == dict(response_id=action[1]['response_id'], outcome='received')
            assert send(action)[1]['outcome'] == 'duplicate'
        else:
            assert payload == dict(code='stale_revision')
            assert send(action)[0] == 409
    client.call(path, expected=409)


def exercise(name, registry, client, grants, current, path, card, reply):
    submit = path + '/responses'
    answer = reply('reject_once')
    if name == 'invalid':
        for change in (dict(proposal_id='other'), dict(proposal_revision=2)):
            client.call(submit, dict(answer, **change), expected=409)
        for invalid in (reply('edit'), reply('edit', correction={'end': start(14)}),
                        reply('edit', correction={'title': 'private'}),
                        reply('edit', correction={'end': '17:00'}),
                        reply('later', wake_at=now().isoformat()), reply('block_topic'),
                        reply('reject_once', correction={'end': start(18)}),
                        dict(answer, required_extensions=['unsupported']), dict(answer, response='other')):
            assert client.call(submit, invalid, expected=422) == dict(code='invalid_contract')
        assert client.call(path) == card
    elif name == 'auth':
        for field in ('owner_id', 'agent_id', 'requester_id', 'respondent_id', 'device_session'):
            client.call(submit, dict(answer, **{field: 'other'}), expected=403)
        client.call(submit, dict(answer, grant=dict(card['grant'], purpose='other')), expected=403)
        client.call(submit, answer, origin=None, expected=403)
        client.call(submit, answer, origin='https://foreign.invalid', expected=403)
        client.call(path, headers=[], expected=403)
        client.call(path, headers=[('X-Device-Session', card['device_session'])], expected=403)
        other = Client(client.port, client.provider)
        other.login('another-owner')
        assert other.call(path, expected=404) == dict(code='not_found')
        other.call(submit, answer, expected=404)
        client.call(path, headers=[('Cookie', 'hearts_session=' + client.credential),
                                   ('X-Device-Session', other.credential)], expected=403)
        assert client.call(path) == card
    elif name == 'race':
        competing_devices(registry, client, path, card, reply)
    elif name == 'revoked':
        client.call(submit, reply('edit', correction={'end': start(18)}))
        client.revoke(grants['body'])
        client.call(path, expected=403)
        client.call(submit, answer, expected=403)
    elif name == 'expired':
        clock('11:09')
        client.call(path, expected=409)
        client.call(submit, answer, expected=409)
    elif name == 'forgotten':
        forget_mail(registry, (client.credential,), current)
        client.call(path, expected=409)
        client.call(submit, answer, expected=409)
