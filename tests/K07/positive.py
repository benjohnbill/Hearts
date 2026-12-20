import sys

from tests.K03.fixture import cluster, compose
from tests.replay import replay


def joined(endpoint):
    from urllib.parse import urlsplit
    from tests.replay.transport import transport
    from tests.C01.joined import connected
    from tests.K07.fixture import NOTICE, request, start
    from contracts import handoffs
    with transport(urlsplit(endpoint).netloc) as local:
        with connected(f'http://127.0.0.1:{local.server_port}') as (registry, client, grants, read):
            credentials = (client.credential,)
            mail, event = grants['body'][1], grants['calendar'][1]
            apply = registry.policies['apply_observation']
            message = read('body').observation
            observed = read('calendar').observation
            apply(credentials, message, grant_id=mail['grant_id'], notice=NOTICE)
            query = request(client, event, [message['read_id'], observed['read_id']])
            route = dict(grant_id=event['grant_id'], sources=[mail['grant_id']])
            ask = registry.policies['evidence']
            waiting = ask(credentials, query, **route)
            assert not waiting.complete and waiting.applied_read_ids == [message['read_id']]
            assert waiting.observed_states == []
            apply(credentials, observed, grant_id=event['grant_id'])
            answer = ask(credentials, query, **route)
            assert answer.complete and answer.applied_read_ids == query['required_read_ids']
            claim, = answer.claims
            state, = answer.observed_states
            assert claim['speaker'] == 'organizer' and claim['kind'] == 'announcement'
            assert claim['provenance']['source_ref'] == 'mail-2' and claim['provenance']['source_revision'] == 2
            assert claim['values']['body']['start'] == start(16) and 'author_zone' not in claim
            assert state['values']['start'] == start(14) and state['source_revision'] == 7
            for part in answer.replies:
                handoffs.encode('H02Reply', part)
                assert part['known_at'] == query['known_at'] and part['valid_at'] == query['valid_at']
                assert part['valid_until'] == mail['grant']['valid_until']
            assert registry.policies['evidence_at_use'](credentials, query, answer, **route) == answer


def timing():
    from tests.K07.fixture import at, t, scene, start
    with scene() as s:
        s.event_read()
        assert s.announce(s.mail, 'm0', 16)['outcome'] == 'received'
        assert s.announce(s.mail, 'm0', 16)['outcome'] == 'duplicate'
        with at(12):
            s.announce(s.mail, 'm1', 16)
            before = s.ask(['m1', 'e1'], s.mail)
            assert not before.complete and before.applied_read_ids == ['m1']
            assert before.observed_states == [] and len(before.claims) == 1
        with at(13):
            s.event_read('e1', 8, 16, occurred=t(11))
            later = s.ask(['m0','m1','e1'], s.mail, revision=8, valid=t(11))
            assert later.complete and len(later.claims) == 1
            assert later.observed_states[0]['values']['start'] == start(16)
            old = s.ask(['e0'], valid=t(11), known=t(12))
            assert old.observed_states[0]['values']['start'] == start(14)
            assert s.ask(['e0'], valid=t(10)).complete
            assert not s.ask(['e0'], valid=t(11), known=t(13)).complete
            assert not s.ask(['e1'], revision=8, known=t(12)).complete


def correction():
    from tests.K07.fixture import at, t, scene, start
    from unittest import TestCase
    with scene() as s:
        s.event_read()
        s.announce(s.mail, 'm0', 16)
        revised, _ = s.connect('mail-3')
        with at(12):
            s.announce(revised, 'm1', 17, previous=s.mail)
            answer = s.ask(['m1','e0'], s.mail, revised)
            assert answer.complete and answer.claims[0]['values']['body']['start'] == start(17)
            assert answer.observed_states[0]['values']['start'] == start(14)
            assert not s.ask(['m0','e0'], s.mail).complete
            s.api['forget_evidence'](s.credentials, account_id=revised['account_id'], agent_id='career',
                                     grant_id=revised['grant_id'], evidence_id=answer.claims[0]['evidence_id'])
        with at(13):
            current = s.ask(['m0','m1','e0'], s.mail, revised)
            assert not current.complete and not current.claims
            past = s.ask(['m0','e0'], s.mail, known=t(11))
            assert past.complete and past.claims[0]['values']['body']['start'] == start(16)
            assert not s.ask(['m1','e0'], revised, known=t(12)).claims
            assert not s.ask(['m0','e0'], s.mail, valid=t(11), known=t(13)).claims
            with TestCase().assertRaises(PermissionError):
                s.announce(revised, 'resync', 17, previous=s.mail)
            with s.api['authenticated'](s.credentials, account_id=s.mail['account_id'], agent_id='career',
                                        grant_id=s.mail['grant_id']) as (tx, _):
                assert tx.connection.execute('SELECT count(*) FROM evidence_item WHERE grant_id=%s',
                                             (revised['grant_id'],)).fetchone() == (0,)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        from tests.K04.fixture import run
        run(lambda: joined(sys.argv[1]), timing, correction)
    else:
        with cluster(), replay(witnessed=True, compose=True) as provider:
            compose('run', '--no-deps', '--rm', '-T', 'worker', 'python', '-m', 'tests.K07.positive', provider.url)
            view = provider.control('observe')
            assert view['counts'] == [0,0,0] and view['dispatches'] == 0
            assert [row['path'] for row in view['reads']] == ['/mail','/calendar']
