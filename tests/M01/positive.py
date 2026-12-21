import sys
from datetime import datetime
from tests.K03.fixture import cluster, compose


def preferences():
    from tests.M01.fixture import scene
    from tests.K07.fixture import request, t, at
    with scene() as (s, m):
        assert m.feedback('msg1', '앞으로 일정 요약은 한국어로 해줘') == m.feedback('msg1', '앞으로 일정 요약은 한국어로 해줘')
        assert s.memory(s.event).preference().hits[0].value == 'ko'
        _, fresh = s.connect('another-mail')
        alternative = s.memory(fresh)
        assert alternative.summary_context()[0] == {'language': 'ko'}
        with at(11):
            m.exception('msg2', 'en', until=datetime.fromisoformat(t(13)))
            assert m.preference().hits[0].value == 'en'
            assert alternative.summary_context()[0] == {'language': 'en'}
            s.event_read()
            s.registry.delegations['evidence'] = lambda *args: datetime.fromisoformat(t(19))
            first = request(s.client, s.event, ['e0'], task='task-1')
            second = request(s.client, s.event, ['e0'], task='task-2')
            m.feedback('msg3', '이번만 일정 요약은 일본어로 해줘', request=first)
            assert m.preference(request=first).hits[0].value == 'ja'
            assert m.preference(request=second).hits[0].value == 'en'
        with at(13):
            assert m.preference().hits[0].value == 'ko'
            assert m.preference(valid_at=datetime.fromisoformat(t(12))).hits[0].value == 'en'
            pending = m.propose('chat', 'en', ['turn-a', 'turn-b'])
            assert m.preference().hits[0].value == 'ko'
            mid = m.respond('chat', pending, 'answer', '네')
            current = m.preference().hits[0]
            assert current.memory_id == mid and current.basis == 'confirmed'
            assert current.sources == (('turn-a','turn-b','answer'),)
            assert m.respond('chat', pending, 'answer', '네') == 'unchanged'
            m.remove_source('turn-a')
            assert m.preference().status == 'missing'


def lookup():
    from tests.M01.fixture import scene
    with scene() as (s, m):
        a = m.record('person-1', 'name', '김민수', 'p1', identity=True)
        m.record('person-2', 'name', '김민수', 'p2', identity=True)
        m.record('person-3', 'name', 'person-1 teammate', 'p3', identity=True)
        assert m.search('person-1').hits[0].memory_id == a
        assert m.search('민수', subject='person-1').hits[0].memory_id == a
        assert m.search(a).hits[0].subject == 'person-1'
        assert m.search('p2').hits[0].subject == 'person-2'
        m.record('trip', 'venue', 'Hall A', 'result1', proofs=[['a'], ['b']])
        m.record('trip', 'total', '30', 'result2', proofs=[['a','b']])
        assert m.search('total').hits[0].sources == (('a','b'),)
        assert m.remove_source('a') == 1
        assert m.search('venue').hits[0].sources == (('b',),)
        assert m.search('total').status == 'missing'
        m.remove_source('b')
        assert m.search('venue').status == 'missing'


def evidence():
    from tests.K04.fixture import route
    from tests.M01.fixture import scene
    from tests.K07.fixture import request, start, at, t
    with scene() as (s, m):
        s.event_read()
        s.announce(s.mail, 'm0', 16)
        revised, _ = s.connect('mail-3')
        sources = [s.mail['grant_id'], revised['grant_id']]
        with at(12):
            s.announce(revised, 'm1', 17, previous=s.mail, until=t(18))
            q = request(s.client, s.event, ['m1','e0'])
            result = m.search('mail-3', request=q, sources=sources)
            item, = result.hits
            assert item.value == start(17) and item.end == datetime.fromisoformat(t(18))
            observed = m.search('start', kind='observed', request=q, sources=sources)
            assert observed.hits[0].value == start(14)
            assert item.speaker == 'organizer' and item.revision == 2
            assert m.at_use(result, query='mail-3', request=q, sources=sources) == result
            m.record('event', 'summary', 'updated', 'sum', proofs=[[item.memory_id]], request=q, sources=sources)
            assert m.search('summary', request=q, sources=sources).hits[0].value == 'updated'
            assert m.search('summary').status == 'missing'
            assert m.search('mail-2', request=q, sources=sources).status == 'missing'
            calendar = observed.hits[0].memory_id
            m.record('event', 'comparison', 'changed', 'compare',
                     proofs=[[item.memory_id, calendar]], request=q, sources=sources)
            survivor = m.record('event', 'scheduled', 'yes', 'schedule',
                                proofs=[[item.memory_id], [calendar]], request=q, sources=sources)
            s.api['forget_evidence'](s.credentials, account_id=revised['account_id'], agent_id='career',
                                     grant_id=revised['grant_id'], evidence_id=item.memory_id)
            # Check physical deletion before any search or restore can hide orphaned rows.
            with s.api['authenticated'](s.credentials, **route(s.event)) as (tx, _):
                rows = tx.connection.execute("SELECT memory_id::text FROM memory_field WHERE kind='derived'")
                assert rows.fetchall() == [(survivor,)]
            remaining = request(s.client, s.event, ['e0'])
            assert m.search('scheduled', request=remaining).hits[0].sources == ((calendar,),)
        with at(13):
            current = request(s.client, s.event, ['m0','m1','e0'])
            assert m.search('summary', request=current, sources=sources).status == 'missing'
            assert m.search('body.start', request=current, sources=sources).status == 'missing'
            old = request(s.client, s.event, ['m0','e0'], known=t(11))
            assert m.search('body.start', request=old, sources=sources).hits[0].value == start(16)
            s.api['forget_evidence'](s.credentials, **route(s.event), evidence_id=calendar)
            with s.api['authenticated'](s.credentials, **route(s.event)) as (tx, _):
                assert not tx.connection.execute("SELECT 1 FROM memory_field WHERE kind='derived'").fetchone()


if __name__ == '__main__':
    if len(sys.argv) > 1:
        from tests.K04.fixture import run
        run(preferences, lookup, evidence)
    else:
        from tests.M01.alerts import replay_feedback
        with cluster():
            compose('run','--no-deps','--rm','-T','worker','python','-m','tests.M01.positive','inside')
            replay_feedback()
