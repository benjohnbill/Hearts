"""D13 meeting policy checks. No D04 delivery or real device is simulated as a pass."""
import os
import sys
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from tests.K03.fixture import compose


def replay_feedback():
    from tests.replay import replay
    with replay(witnessed=True, compose=True) as provider:
        provider.control('reset')
        provider.control('advance', seconds=50*60)
        compose('run', '--no-deps', '--rm', '-T', 'worker', 'python', '-B',
                '-m', 'tests.M01.alerts', provider.url)
        observed = provider.control('observe')
        assert observed['dispatch_coverage'] == 'complete'
        assert observed['counts'] == [0, 0, 0] and not observed['dispatches'] and not observed['destination_requests']


TURNS = (
    ('왜 이렇게 늦게 알려줘?', 'explain'),
    ('다음에는 바로 알려줘', 'clarify'),
    ('', 'unchanged'),
    ('아니요', 'unchanged'),
    ('이번만이야', 'unchanged'),
    ('앞으로 면접 시간 변경은 회의 중에도 바로 알려줘', 'restricted'),
)


@patch.dict(os.environ, HEARTS_INTERVIEW_ALERTS='0')
def proposal_feedback():
    from server.evidence.store import Notice
    from tests.C02.fixture import EVENT, clock, connected
    from tests.K04.fixture import route
    with connected(sys.argv[1]) as (registry, client, grants, _, refresh):
        policies = registry.policies
        creds = (client.credential,)
        clock('11:00')
        event, mail = policies['calendar_evidence'].refresh(creds, refresh).observations
        policies['apply_observation'](creds, mail, grant_id=refresh.mail[0], notice=Notice(EVENT, 'organizer'))
        policies['apply_observation'](creds, event, grant_id=refresh.calendar)
        card = policies['calendar_decision'].decide(creds, refresh)
        path = '/v1/proposals/' + card['proposal_id']
        endpoint = path + '/alert-feedback'
        revision = card['proposal_revision']
        memory = policies['memory'](creds, **route(grants['calendar']))
        original = memory.feedback('base', '앞으로 일정 요약은 한국어로 해줘')
        for text, action in TURNS + (('네', 'restricted'), ('다음에는 바로 알려줘', 'clarify')):
            body = dict(proposal_revision=revision, text=text)
            result = client.call(endpoint, body)
            assert result['action'] == action and result['explanation_requested'] == (action == 'explain')
            assert not result['preference_changed'] and result['meeting_policy'] == 'confirmed_deadline_only'
            assert 'confirmation_token' not in result
            if action in ('restricted', 'clarify'):
                assert '기한' in result['message']
        client.call(endpoint, dict(body, proposal_revision=revision + 1), expected=409)
        client.call(endpoint, dict(body, approve=True), expected=422)
        client.call(endpoint, body, headers=[], expected=403)
        assert memory.preference().hits[0].memory_id == original and client.call(path) == card
        with policies['authenticated'](creds, **route(grants['calendar'])) as (tx, _):
            assert tx.connection.execute('SELECT memory_id::text FROM memory_field').fetchall() == [(original,)]
            assert not tx.connection.execute('SELECT 1 FROM prevention.proposal_response').fetchone()
        client.revoke(grants['body'])
        client.call(endpoint, body, expected=403)


@patch.dict(os.environ)
def opt_in():
    os.environ.pop('HEARTS_INTERVIEW_ALERTS', None)
    for category in (None, 'interview'):
        exercise_consent(category)


def exercise_consent(category):
    from dataclasses import replace
    from server.evidence.store import Notice
    from server.state import now
    from tests.C02.fixture import EVENT, clock, connected
    from tests.K04.fixture import route
    with connected(sys.argv[1]) as (registry, client, grants, _, refresh):
        api = registry.policies
        creds = (client.credential,)
        clock('11:00')
        event, mail = api['calendar_evidence'].refresh(creds, refresh).observations
        notice = Notice(EVENT, 'organizer', category=category)
        api['apply_observation'](creds, mail, grant_id=refresh.mail[0], notice=notice)
        api['apply_observation'](creds, event, grant_id=refresh.calendar)
        calendar = api['calendar_decision']
        card = calendar.decide(creds, refresh)
        key, rev = card['proposal_id'], card['proposal_revision']
        path = '/v1/proposals/' + key + '/alert-feedback'
        settings = f'/v1/accounts/{refresh.account_id}/agents/career/interview-alerts'
        initial = client.call(settings)
        assert initial['meeting_policy'] == 'interview_opt_in'
        assert not initial['saved'] and not initial['enabled']
        facts = dict(at=now(), next_review=now()+timedelta(minutes=40), confirmed_deadline=None,
                     deferred=False, quiet=False, duplicate=False, authorized=True)
        def check(**changes):
            with api['authenticated'](creds, **route(grants['calendar'])) as (tx, device):
                return api['meeting_proposal_block'](tx, device, creds, key, rev, **dict(facts, **changes))
        assert check() == 'meeting'
        def ask():
            question = client.call(path, dict(proposal_revision=rev, text='다음에는 바로 알려줘'))
            assert question['action'] == 'clarify' and '이 계정' in question['message']
            answer = dict(proposal_revision=rev, accept=True)
            answer['confirmation_token'] = question['confirmation_token']
            return answer
        stale = ask()
        assert not client.call(settings)['saved'] and check() == 'meeting'
        client.call(path, dict(proposal_revision=rev, text='네'))
        client.call(path + '/confirm', stale, expected=409)
        assert not client.call(path + '/confirm', dict(ask(), accept=False))['enabled']
        assert check() == 'meeting'
        answer = ask()
        client.call(path + '/confirm', dict(answer, proposal_revision=rev+1), expected=409)
        assert client.call(path + '/confirm', answer)['preference_changed']
        client.call(path + '/confirm', answer, expected=409)
        assert not client.call(path + '/confirm', dict(ask(), accept=False))['preference_changed']
        assert client.call(settings)['enabled']
        memory = api['memory'](creds, **route(grants['calendar']))
        assert len(memory.preference('meeting.interview').hits) == 1
        if category is None:
            assert check() == 'meeting'
            assert calendar.decide(creds, refresh, in_meeting=True)['decision'] == 'defer'
            return
        assert check() is None and check(duplicate=True) == 'suppress'
        assert check(quiet=True) == 'quiet' and check(deferred=True) == 'deferred'
        assert check(authorized=False) == 'suppress'
        assert calendar.decide(creds, refresh, in_meeting=True) is None
        pending = ask()
        assert client.call(settings + '/disable', {})['preference_changed']
        assert not client.call(settings + '/disable', {})['preference_changed']
        client.call(path + '/confirm', pending, expected=409)
        assert check() == 'meeting' and memory.preference('meeting.interview').status == 'missing'
        assert client.call(path + '/confirm', ask())['enabled']
        pending = ask()
        assert memory.forget(memory.preference('meeting.interview').hits[0].memory_id)
        client.call(path + '/confirm', pending, expected=409)
        assert not client.call(settings)['enabled']
        assert client.call(path + '/confirm', ask())['enabled']
        # A fresh authorized pair in a meeting: produce only one candidate.
        fresh = replace(refresh, opportunity_id='new-opportunity', refresh_id='fresh')
        event, mail = api['calendar_evidence'].refresh(creds, fresh).observations
        api['apply_observation'](creds, mail, grant_id=fresh.mail[0], notice=notice)
        api['apply_observation'](creds, event, grant_id=fresh.calendar)
        assert calendar.decide(creds, fresh, in_meeting=True)['decision'] == 'notify_now'
        assert calendar.decide(creds, fresh, in_meeting=True) is None


@patch.dict(os.environ, HEARTS_INTERVIEW_ALERTS='1')
def next_wednesday():
    from server.memory import interview
    from tests.K04.fixture import fixture, route
    with fixture() as (registry, client):
        owner = str(uuid4())
        registry.policies['evidence_resource'] = lambda tx, grant: (
            ['headers'] if grant['operation'] == 'headers' else ['start', 'end'])

        def session(day, event):
            client.login(owner)
            uri = client.start(operation='connect', agent_id='career', purpose='compare',
                               mail_source='mail-' + str(event - 40), calendar_source=f'demo-calendar/cal-{event}')
            _, calendar = client.call('/v1/access/complete', client.provider.code(uri, 'personal'))['grants']
            return memory(day, calendar, ['start', 'end'])

        def memory(day, source, fields):
            grant = client.call('/v1/access/grants', dict(route(source), operation='aws', recipient='hearts',
                                purpose='compare', channel='internal', fields=fields,
                                valid_until=f'2027-01-{day}T12:10:00+09:00'))
            return registry.policies['memory']((client.credential,), **route(grant))

        with patch.dict(os.environ, HEARTS_NOW='2027-01-13T11:50:00+09:00'):
            first = session(13, 42)
            mid = first.feedback('baseline', '앞으로 일정 요약은 한국어로 해줘')
            first.record('event-42', 'room', 'Private', 'earlier')
            for index, (text, action) in enumerate(TURNS):
                assert first.feedback(f'turn-{index}', text) == ('clarify' if action == 'restricted' else action)
                assert first.preference().hits[0].memory_id == mid
            with first._session() as (tx, grant, device):
                db = tx.connection
                challenge = interview.challenge(db, device, datetime.fromisoformat('2027-01-13T11:55:00+09:00'))
                assert interview.confirm(db, first.vault, grant, device, challenge['confirmation_token'], True)
        with patch.dict(os.environ, HEARTS_NOW='2027-01-20T11:10:00+09:00'):
            new = session(20, 43)
            assert new.credentials != first.credentials
            assert new.preference().hits[0].memory_id == mid
            assert new.search('Private').status == 'missing'
            assert new.preference('meeting.interview').hits[0].basis == 'confirmed'
            settings = f"/v1/accounts/{new.route['account_id']}/agents/career/interview-alerts"
            assert client.call(settings)['enabled']
            ordinary = memory(20, client.connect()['grants'][0], ['headers'])
            assert ordinary.search('Private').status == 'missing'
            for scope in ({'agent': 'other'}, {'subject': 'work'}):
                other = memory(20, client.connect(**scope)['grants'][1], ['start', 'end'])
                assert other.preference().status == 'missing'
            block = registry.policies['meeting_alert_block']
            at = datetime.fromisoformat(os.environ['HEARTS_NOW'])
            meeting = dict(at=at, next_review=at + timedelta(minutes=40), confirmed_deadline=None,
                           authorized=True, duplicate=False, quiet=False, deferred=False)
            # No topic or preference can open a nonurgent meeting exception.
            assert block(**meeting) == 'meeting'
            urgent = dict(meeting, confirmed_deadline=at + timedelta(minutes=20))
            assert block(**urgent) is None
            for change, reason in [({'duplicate': True}, 'suppress'), ({'authorized': False}, 'suppress'),
                                   ({'deferred': True}, 'deferred'), ({'quiet': True}, 'quiet'),
                                   ({'quiet': True, 'user_allows_urgent': True}, 'quiet'),
                                   ({'confirmed_deadline': at}, 'expired')]:
                assert block(**dict(urgent, **change)) == reason
            client.revoke(first.route)
            assert not client.call(settings)['enabled']
            assert new.preference().status == 'missing'


if __name__ == '__main__':
    from tests.K04.fixture import run
    run(proposal_feedback, opt_in, next_wednesday)
