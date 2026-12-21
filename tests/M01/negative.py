import sys
from unittest import TestCase

from tests.K03.fixture import cluster, compose

check = TestCase()


def feedback():
    from tests.M01.fixture import scene
    from tests.K07.fixture import at, request
    from tests.K04.fixture import route
    with scene() as (s, m):
        for text in ('왜 이렇게 늦게 알려줘?', '다음부터 바로 알려줘', '이번만이야', '',
                     '팀장이 “앞으로 일정 요약은 영어로 해줘”라고 했어', '네', '앞으로 일정 요약은 영어로 해주지 마'):
            assert m.feedback('ignored', text) in ('unchanged','clarify','explain')
        assert m.preference().status == 'missing'
        m.feedback('base', '앞으로 일정 요약은 한국어로 해줘')
        assert m.exception('no-period', 'ja') == 'clarify'
        pending = m.propose('chat','en',['s1'])
        with check.assertRaises(PermissionError):
            m.respond('wrong', pending, 'y', '네')
        assert m.respond('chat', pending, 'n', '아니') == 'unchanged'
        assert m.respond('chat', pending, 'y', '네') == 'unchanged'
        old = m.propose('chat','en',['s1'])
        latest = m.propose('chat','ja',['s2'])
        assert m.respond('chat',old,'late','네') == 'unchanged'
        with at(15), check.assertRaises(PermissionError):
            m.respond('chat',latest,'expired','네')
        assert m.preference().hits[0].value == 'ko'
        with check.assertRaises(PermissionError):
            m.exception('bad','en',request=request(s.client,s.event,['e0'],task='unassigned'))
        with check.assertRaises(PermissionError):
            s.api['memory'](('invalid',), **route(s.event)).preference()


def isolation():
    from tests.M01.fixture import scene
    from tests.K04.fixture import route
    with scene() as (s, m):
        mid = m.record('private-person', 'name', '민수', 'one', identity=True)
        for options in ({'subject':'work'}, {'agent':'other'}):
            calendar = s.client.connect(**options)['grants'][1]
            s.allowed[calendar['grant_id']] = ['start','end']
            grant = s.client.aws(calendar, ['start','end'])
            other = s.memory(grant)
            for query in ('민수', 'private-person', mid, 'one'):
                assert other.search(query).status == 'missing'
            assert not other.forget(mid)
            forged = dict(route(s.event), agent_id=grant['agent_id'], account_id=grant['account_id'])
            with check.assertRaises(PermissionError):
                s.api['memory'](s.credentials, **forged).search('민수')
        assert m.search('민수').hits[0].memory_id == mid
        s.client.revoke(s.event)
        with check.assertRaises(PermissionError):
            m.search('민수')


def held_out():
    from tests.M01.fixture import scene
    with scene() as (_, m):
        m.record('a', 'name', '김민수', 'first', identity=True)
        m.record('b', 'name', '김민수', 'second', identity=True)
        assert m.search('김민수').status == 'clarify' and not m.search('김민수').hits
        m.record('job', 'meeting location', 'Interview room West', 'room-a')
        # Test unseen wording before changing retrieval. Unsupported paraphrases must abstain.
        queries = [('ROOM west', 'room-a'), ('meeting   location', 'room-a'),
                   ('Where is the meeting location?', 'room-a'), ('Find my interview room West', 'room-a'),
                   ('interview', 'room-a'), ('office elsewhere', None), ('unlisted', None)]
        for query, expected in queries:
            result = m.search(query)
            if expected:
                assert result.status == 'found' and any((expected,) in hit.sources for hit in result.hits[:5])
            else:
                assert result.status == 'missing' and not result.hits
        m.record('job', 'meeting location', 'Interview room East', 'room-b')
        assert m.search('interview', limit=1).status == 'conflict'


def conflict():
    from server.evidence.store import Notice
    from tests.K07.fixture import request, EVENT
    from tests.M01.fixture import scene
    with scene() as (s, m):
        s.event_read()
        s.announce(s.mail, 'm0', 16)
        other, _ = s.connect('another')
        s.announce(other, 'm1', 17, notice=Notice(EVENT,'different'), previous=s.mail)
        result = m.search('mail-2', request=request(s.client,s.event,['m0','m1','e0']),
                          sources=[s.mail['grant_id'], other['grant_id']], limit=1)
        assert result.status == 'conflict' and result.conflicts == ('announcement.start',)
        with check.assertRaises(PermissionError):
            m.record('demo','derived','untrusted','fake',proofs=[[result.hits[0].memory_id]])


def stale():
    from tests.M01.fixture import scene
    from tests.K07.fixture import request, at
    with scene() as (s, m):
        s.event_read()
        s.announce(s.mail,'m0',16,until='2027-01-11T10:12:00+09:00')
        query = request(s.client,s.event,['m0','e0'])
        sources = [s.mail['grant_id']]
        result = m.search('mail-2',request=query,sources=sources)
        with at(12), check.assertRaises(PermissionError):
            m.at_use(result,query='mail-2',request=query,sources=sources)
        s.client.revoke(s.mail)
        with check.assertRaises(PermissionError):
            m.at_use(result,query='mail-2',request=query,sources=sources)


def restore_memory():
    import psycopg
    from datetime import datetime
    from tests.M01.fixture import scene
    from tests.K07.fixture import at, t
    from server.gates import restore
    with scene(admin=True) as (s, m), psycopg.connect(autocommit=True) as admin:
        m.feedback('first','앞으로 일정 요약은 한국어로 해줘')
        with at(11):
            mid = m.feedback('new','앞으로 일정 요약은 영어로 해줘')
        tables = ('memory_field','memory_dependency')
        backup = {}
        with restore(admin):
            for table in tables:
                with admin.cursor().copy('COPY public.' + table + ' TO STDOUT') as stream:
                    backup[table] = b''.join(stream)
        with at(12):
            assert m.forget(mid) and not m.forget(mid)
            assert m.preference().status == 'missing'
            with restore(admin):
                admin.execute('TRUNCATE memory_field, memory_dependency')
                for table in tables:
                    with admin.cursor().copy('COPY public.' + table + ' FROM STDIN') as stream:
                        stream.write(backup[table])
                with check.assertRaises(PermissionError):
                    m.preference()
                assert s.api['memory_reconcile'](admin) == 1
            assert m.preference().status == 'missing'
            assert m.preference(known_at=datetime.fromisoformat(t(11))).status == 'missing'
            assert m.preference(known_at=datetime.fromisoformat(t(10))).hits[0].value == 'ko'
            with check.assertRaises(PermissionError):
                m.feedback('new','앞으로 일정 요약은 영어로 해줘')
            m.feedback('fresh','앞으로 일정 요약은 영어로 해줘')
            assert m.preference().hits[0].value == 'en'


def restore_revoked_source():
    import psycopg
    from server.gates import restore
    from tests.M01.fixture import scene
    from tests.K07.fixture import request

    for parent in (False, True):
        with scene(admin=True) as (s, m), psycopg.connect(autocommit=True) as admin:
            s.event_read()
            s.announce(s.mail, 'm0', 16)
            mail = s.mail['grant_id']
            q = request(s.client, s.event, ['m0', 'e0'])
            ref = m.search('mail-2', request=q, sources=[mail]).hits[0].memory_id
            mid = m.record('event', 'summary', 'announced', 'sum', proofs=[[ref]],
                           request=q, sources=[mail])
            with restore(admin):
                target = admin.execute('SELECT parent_id FROM access_grant WHERE grant_id=%s',
                                       (mail,)).fetchone()[0] if parent else mail
                admin.execute('CREATE TEMP TABLE saved_input AS SELECT * FROM evidence_item WHERE grant_id=%s', (mail,))
                admin.execute('CREATE TEMP TABLE saved_field AS SELECT * FROM memory_field WHERE memory_id=%s', (mid,))
                admin.execute('CREATE TEMP TABLE saved_dep AS SELECT * FROM memory_dependency WHERE memory_id=%s', (mid,))
            s.client.revoke(dict(s.mail, grant_id=target))
            with restore(admin):
                exists = 'SELECT 1 FROM memory_field WHERE memory_id=%s'
                assert not admin.execute(exists, (mid,)).fetchone()
                # Restore the pre-withdrawal public state, leaving prevention.record intact.
                admin.execute('UPDATE access_grant SET withdrawn_at=NULL WHERE grant_id=%s', (target,))
                admin.execute('INSERT INTO evidence_item SELECT * FROM saved_input')
                admin.execute('INSERT INTO memory_field SELECT * FROM saved_field')
                admin.execute('INSERT INTO memory_dependency SELECT * FROM saved_dep')
                assert admin.execute(exists, (mid,)).fetchone()
                assert s.api['memory_reconcile'](admin) == 1
                assert not admin.execute(exists, (mid,)).fetchone()
                assert s.api['memory_reconcile'](admin) == 0


if __name__ == '__main__':
    if len(sys.argv) > 1:
        from tests.K04.fixture import run
        if sys.argv[1] == 'restore':
            run(restore_memory, restore_revoked_source)
        else:
            run(feedback, isolation, held_out, conflict, stale)
    else:
        with cluster():
            compose('run','--no-deps','--rm','-T','worker','python','-m','tests.M01.negative','inside')
            compose('run','--no-deps','--rm','-T','migrate','python','-m','tests.M01.negative','restore')
