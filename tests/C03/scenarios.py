"""Exercise the real decision policy in a disposable worker with PostgreSQL."""
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from unittest import TestCase

from contracts import core
from server.calendar.decision.module import CalendarDecision
from server.evidence.store import Notice
from server.state import now
from tests.C02.fixture import EVENT, clock, connected, start
from tests.C02.scenarios import forget_mail
from tests.receiver.client_api import ClientAPI


def verify_card(card, event, mail, end):
    core.validate('H03', card)
    assert card['decision'] == 'notify_now' and card['origin'] == 'discovery'
    assert card['proposal_revision'] == 1 and 'task_id' not in card and 'expires_at' not in card
    assert card['missing_permissions'] == ['calendar.write'] and card['limits']
    assert card['grant'] == event['grant']
    change = card['change']
    assert change['action'] == 'calendar.change' and change['target'] == EVENT
    assert change['target_revision'] == event['source_revision']
    assert change['before'] == {k: event['values'][k] for k in ('start', 'end')}
    assert mail['values']['body'] == {'start': start(16)}
    assert change['after'] == dict(start=start(16), end=end)
    assert change['time_zone'] == 'Asia/Seoul' and change['recipients'] == []
    assert '공지에는 종료 시각이 없어' in card['reason'] and '유지' in card['reason']
    assert [(r['source_ref'], r['source_revision']) for r in card['evidence']] == [
        (EVENT, event['source_revision']), ('mail-2', 2)]
    assert datetime.fromisoformat(card['valid_until']) == datetime.fromisoformat('2027-01-11T11:09:00+09:00')
    authority = {k: event[k] for k in ('requester_id', 'owner_id', 'agent_id', 'roles')}
    authority.update(device_sessions=[event['device_session']], accounts=[event['account_id']],
                     grants=[event['grant']])
    receiver = ClientAPI(now(), authority)
    receiver.publish(card)
    path = '/v1/proposals/' + card['proposal_id']
    assert receiver.receive('GET', path, event['device_session'], None) == (200, card)
    return receiver


def verify_retired(receiver, card, retired):
    assert retired['decision'] == 'suppress' and 'change' not in retired
    assert retired['proposal_id'] == card['proposal_id'] and retired['proposal_revision'] == 2
    receiver.publish(retired)
    receiver.publish(card)  # A late delivery must not revive it.
    path = '/v1/proposals/' + card['proposal_id']
    session = card['device_session']
    assert receiver.receive('GET', path, session, None)[0] == 409
    response = {k: card[k] for k in ('contract_version', 'required_extensions', 'requester_id',
                'owner_id', 'agent_id', 'roles', 'device_session', 'grant', 'proposal_id', 'proposal_revision')}
    response.update(handoff='H04', respondent_id=card['owner_id'], response_id='answer',
                    responded_at=now().isoformat(), response='accept', scope='goal')
    assert receiver.receive('POST', path + '/responses', session, response)[0] == 409


def run(name, endpoint):
    with connected(endpoint) as (registry, client, grants, old, current):
        creds = (client.credential,)
        service = registry.policies['calendar_decision']
        evidence = registry.policies['calendar_evidence']
        apply = registry.policies['apply_observation']

        def mail(row):
            return apply(creds, row, grant_id=current.mail[0], notice=Notice(EVENT, 'organizer'))

        def calendar(row):
            return apply(creds, row, grant_id=current.calendar)

        def saved():
            with registry.policies['authenticated'](creds, account_id=current.account_id,
                    agent_id=current.agent_id, grant_id=current.calendar) as (tx, _):
                assert not tx.connection.execute('SELECT 1 FROM step_state').fetchone()
                row, = tx.connection.execute('SELECT decision,reason,proposal_revision FROM calendar_intervention')
                return row

        e0, m0 = evidence.refresh(creds, old).observations
        calendar(e0)
        mail(m0)
        if name == 'consumed':
            assert evidence.evaluate(creds, old).status == 'mismatch'
        wake = now() + timedelta(minutes=50)
        deferred = service.decide(creds, old, in_meeting=True, meeting_end=wake)
        assert deferred['decision'] == 'defer' and 'proposal_id' not in deferred
        assert datetime.fromisoformat(deferred['wake_on']) == wake
        assert mail(m0)['outcome'] == 'duplicate'
        assert service.decide(creds, old, meeting_end=wake) is None
        clock('10:59')
        service = CalendarDecision(registry)
        assert service.wake(creds, current).status == 'deferred'
        assert service.decide(creds, old) is None and service.current(creds, old) is None
        assert saved() == ('defer', 'meeting', 0)
        print('deferred')
        assert input() == 'wake'
        clock('11:00')
        assert service.decide(creds, old) is None
        batch = service.wake(creds, current)
        assert service.decide(creds, old) is None
        if name.endswith('_failure'):
            assert batch.status == 'gap'
            result = service.decide(creds, current)
            assert result['decision'] == 'uncertain' and 'change' not in result
            assert result['status'] == name.split('_')[0] + '_read_failed'
            assert service.current(creds, current) is None
            assert saved() == ('uncertain', result['status'], 0)
            return

        e1, m1 = batch.observations
        assert (m1['read_id'], e1['read_id']) == ('m1', 'e1')
        mail(m1)
        clock('11:02')
        assert service.wake(creds, current).status == 'duplicate'
        retry = replace(current, generation=3, refresh_id='retry')
        assert service.wake(creds, retry).status == 'duplicate'
        assert calendar(e0)['outcome'] == 'duplicate'
        assert service.decide(creds, current) is None
        assert service.current(creds, current) is None
        assert saved() == ('defer', 'meeting', 0)
        clock('11:03')
        calendar(e1)
        if name == 'extended':
            pending = service.decide(creds, current, in_meeting=True, meeting_end=wake)
            assert pending['decision'] == 'defer' and 'change' not in pending
            assert datetime.fromisoformat(pending['wake_on']) == now() + timedelta(minutes=15)
            assert service.decide(creds, current) is None
            assert service.current(creds, current) is None and saved() == ('defer', 'meeting', 0)
            return
        if name == 'consumed':
            assert evidence.evaluate(creds, current).status == 'duplicate'
        if name == 'concurrent':
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(lambda _: service.decide(creds, current), range(4)))
            card, = [value for value in results if value is not None]
        else:
            card = service.decide(creds, current)
        assert now() - wake <= timedelta(minutes=5)
        assert mail(m0)['outcome'] == 'duplicate'
        assert service.decide(creds, current) is None
        if name in ('fixed', 'guests'):
            expected = ('suppress', 'already_matches') if name == 'fixed' else ('uncertain', 'needs_scope')
            assert (card['decision'], card['status']) == expected and 'proposal_id' not in card
            assert saved() == (*expected, 0) and service.current(creds, current) is None
            return

        short = name == 'short'
        end = start(16).replace('16:00', '16:30') if short else start(17)
        receiver = verify_card(card, e1, m1, end)
        assert ('30분' if short else '60분') in card['reason']
        assert saved() == ('notify_now', 'different_start', 1)
        service = CalendarDecision(registry)
        assert service.current(creds, current) == card
        if name == 'withdrawn':
            client.revoke(grants['body'])
            with TestCase().assertRaises(PermissionError):
                service.current(creds, current)
        if name == 'forgotten':
            forget_mail(registry, creds, current)
            assert service.current(creds, current) is None
        if name == 'expired':
            clock('11:09')
            with TestCase().assertRaises(PermissionError):
                service.current(creds, current)
        if name in ('repeat', 'revised', 'resolved_later'):
            print('reread')
            assert input() == 'next'
            newer = replace(current, generation=3, refresh_id='r2')
            e2, m2 = evidence.refresh(creds, newer).observations
            assert service.current(creds, current) is None
            assert service.decide(creds, current, meeting_end=wake + timedelta(hours=1)) is None
            calendar(e2)
            mail(m2)
            result = service.decide(creds, newer)
            latest = service.current(creds, newer)
            if name == 'resolved_later':
                assert latest is None and saved() == ('suppress', 'already_matches', 2)
                verify_retired(receiver, card, result)
                assert service.decide(creds, newer) is None
                return
            assert latest['proposal_id'] == card['proposal_id']
            if name == 'repeat':
                assert result is None and latest == card
            else:
                assert result == latest and latest['proposal_revision'] == 2
                assert latest['change']['after']['end'] == start(18)


if __name__ == '__main__':
    run(*sys.argv[1:])
