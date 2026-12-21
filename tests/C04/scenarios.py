"""Read through actual authenticated HTTP and the independent K01 receiver."""
from dataclasses import replace
import json
import sys

from contracts import core
from server.access.sessions import scoped
from server.evidence.store import Notice
from server.state import now
from tests.C02.fixture import EVENT, clock, connected, start
from tests.receiver.client_api import ClientAPI
from tests.C04.failures import exercise, repeated_decision


def run(name, endpoint):
    with connected(endpoint) as (registry, client, grants, _, current):
        creds = (client.credential,)
        calendar = registry.policies['calendar_decision']
        evidence = registry.policies['calendar_evidence']
        apply = registry.policies['apply_observation']
        clock('11:00')
        event, mail = evidence.refresh(creds, current).observations
        apply(creds, mail, grant_id=current.mail[0], notice=Notice(EVENT, 'organizer'))
        apply(creds, event, grant_id=current.calendar)
        card = calendar.decide(creds, current)
        path = '/v1/proposals/' + card['proposal_id']
        authority = {k: event[k] for k in ('requester_id', 'owner_id', 'agent_id', 'roles')}
        authority.update(device_sessions=[event['device_session']], accounts=[event['account_id']],
                         grants=[event['grant']])
        receiver = ClientAPI(now(), authority)
        receiver.publish(card)
        assert receiver.receive('GET', path, event['device_session'], None) == (200, card)
        print('K01 accepted')
        actual = client.call(path)
        core.validate('H03', actual)
        assert actual == card, [k for k in actual if actual[k] != card.get(k)]
        assert actual['change']['before'] == dict(start=start(14), end=start(15))
        assert actual['change']['after'] == dict(start=start(16), end=start(17))
        assert actual['change']['cost']['amount'] == 0 and actual['change']['effects'] and actual['limits']
        assert len(actual['evidence']) == 2 and 'task_id' not in actual
        assert all(value not in json.dumps(actual, ensure_ascii=False) for value in (
            client.credential, '면접 일정', 'subject', 'title', 'body'))
        assert client.call(path) == card
        with registry.policies['authenticated'](creds, account_id=current.account_id,
                agent_id=current.agent_id, grant_id=current.calendar) as (tx, _):
            assert not tx.connection.execute('SELECT 1 FROM step_state').fetchone()

        def reply(choice, **changes):
            data = {k: actual[k] for k in ('contract_version', 'required_extensions', 'requester_id',
                    'owner_id', 'agent_id', 'roles', 'device_session', 'grant', 'proposal_id', 'proposal_revision')}
            data.update(handoff='H04', respondent_id=actual['owner_id'], response_id='r1',
                        responded_at=now().isoformat(), response=choice, scope='displayed_change')
            return dict(data, **changes)

        submit = path + '/responses'
        if name in ('regrant', 'replacement'):
            client.call(submit, reply('edit', correction={'end': start(18)}))
            assert client.call(path)['proposal_revision'] == 2
            if name == 'regrant':
                client.revoke(grants['body'])
                client.call(path, expected=403)
            new_grant = client.call('/v1/access/grants', dict(account_id=current.account_id,
                agent_id=current.agent_id, grant_id=grants['body']['parent_id'], operation='aws',
                purpose='compare', recipient='hearts', channel='internal', fields=['body'],
                valid_until='2027-01-11T11:09:00+09:00'))
            newer = replace(current, generation=3, refresh_id='r2', mail=(new_grant['grant_id'],))
            e2, m2 = evidence.refresh(creds, newer).observations
            apply(creds, m2, grant_id=newer.mail[0], notice=Notice(EVENT, 'organizer'))
            apply(creds, e2, grant_id=newer.calendar)
            calendar.decide(creds, newer)
            revised = client.call(path)
            assert revised['proposal_revision'] == 3 and revised['change']['after']['end'] == start(17)
            client.call(submit, reply('accept', response_id='old', proposal_revision=2), expected=409)
            assert client.call(path) == revised
        if name == 'older':
            newer = replace(current, generation=3, refresh_id='r2')
            evidence.refresh(creds, newer)
            client.call(path, expected=409)
            client.call(submit, reply('accept'), expected=409)
        task_id = None
        if name in ('approve', 'accept', 'edit'):
            fields = {'correction': {'end': start(18)}} if name == 'edit' else {}
            answer = reply(name, **fields)
            receipt = client.call(submit, answer)
            assert receipt['outcome'] == 'received'
            if name == 'accept' and 'accept' in registry.delegations:
                task_id = receipt['task_id']
                assert task_id
            else:
                assert 'task_id' not in receipt
            assert client.call(submit, answer) == dict(receipt, outcome='duplicate')
            if name != 'edit':
                repeated_decision(registry, client, path, actual, answer, task_id)
            if name == 'edit':
                updated = client.call(path)
                assert updated['proposal_revision'] == 2 and updated['change']['after']['end'] == start(18)
                assert calendar.current(creds, current) == updated
                client.call(submit, reply('approve'), expected=409)
                client.call(submit, reply('edit', correction={'end': start(19)}), expected=409)
                assert client.call(path) == updated
        if name == 'block':
            client.call(submit, reply('block_topic', scope='calendar.change'), expected=422)
            client.call(submit, reply('block_topic', scope='all', confirmed=True), expected=422)
            assert client.call(path) == card
            block = reply('block_topic', scope='calendar.change', confirmed=True)
            assert client.call(submit, block)['outcome'] == 'received'
            client.call(path, expected=409)
            assert calendar.current(creds, current) is None
        if name in ('later', 'edit_later'):
            if name == 'edit_later':
                client.call(submit, reply('edit', correction={'end': start(18)}))
                actual = client.call(path)
            answer = reply('later', response_id='delay', wake_at='2027-01-11T11:03:00+09:00')
            assert client.call(submit, answer)['outcome'] == 'received'
            assert client.call(submit, answer)['outcome'] == 'duplicate'
            client.call(path, expected=409)
            assert calendar.current(creds, current) is None
            newer = replace(current, generation=3, refresh_id='r2')
            clock('11:02')
            assert calendar.wake(creds, newer).status == 'deferred'
            assert calendar.decide(creds, current) is None
            print('deferred')
            assert input() == 'wake'
            clock('11:03')
            assert calendar.decide(creds, current) is None
            e2, m2 = calendar.wake(creds, newer).observations
            apply(creds, m2, grant_id=newer.mail[0], notice=Notice(EVENT, 'organizer'))
            assert calendar.decide(creds, newer) is None
            apply(creds, e2, grant_id=newer.calendar)
            revised = calendar.decide(creds, newer)
            assert revised['proposal_revision'] == actual['proposal_revision'] + 1
            assert revised['change'] == actual['change'] and client.call(path) == revised
            client.call(submit, answer, expected=409)
        if name == 'reject':
            answer = reply('reject_once')
            for outcome in ('received', 'duplicate'):
                expected = dict(outcome=outcome, response_id='r1')
                assert receiver.receive('POST', submit, actual['device_session'], answer) == (200, expected)
                assert client.call(submit, answer) == expected
            assert client.call(path, expected=409) == {'code': 'stale_revision'}
            client.call(submit, reply('reject_once', response_id='r2'), expected=409)
            assert calendar.current(creds, current) is None

        if name in ('block', 'reject'):
            other = replace(current, opportunity_id='other', generation=3, refresh_id='r2')
            e2, m2 = evidence.refresh(creds, other).observations
            apply(creds, m2, grant_id=other.mail[0], notice=Notice(EVENT, 'organizer'))
            apply(creds, e2, grant_id=other.calendar)
            new_card = calendar.decide(creds, other)
            if name == 'reject':
                assert new_card and new_card['proposal_id'] != actual['proposal_id']
                assert client.call('/v1/proposals/' + new_card['proposal_id']) == new_card
            else:
                assert new_card is None

        exercise(name, registry, client, grants, current, path, actual, reply)
        with scoped(registry.database, creds, current.account_id, current.agent_id) as (tx, _):
            tasks = tx.connection.execute('SELECT DISTINCT task_id FROM step_state').fetchall()
            assert tasks == ([(task_id,)] if task_id else [])
            count, = tx.connection.execute('SELECT count(*) FROM prevention.proposal_response').fetchone()
            none = ('view', 'invalid', 'auth', 'older', 'expired', 'forgotten')
            expected = 2 if name == 'edit_later' else int(name not in none)
            assert count == expected
            if name == 'revoked':
                assert not tx.connection.execute('SELECT 1 FROM proposal_edit').fetchone()


if __name__ == '__main__':
    run(*sys.argv[1:])
