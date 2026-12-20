import sys
from unittest import TestCase

from tests.K03.fixture import cluster, compose


check = TestCase()


def permissions():
    from tests.K07.fixture import scene, request, NOTICE, at, t, start
    with scene() as s:
        s.event_read()
        s.announce(s.mail, 'm0', 16)
        row = s.observation(s.mail, 'late', 2, {'body': {'start': start(16)}})
        query = request(s.client, s.event, ['e0', 'm0'])
        route = dict(grant_id=s.event['grant_id'], sources=[s.mail['grant_id']])
        answer = s.api['evidence'](s.credentials, query, **route)
        assert answer.complete
        with check.assertRaises(PermissionError):
            s.api['evidence'](('not-a-session',), query, **route)
        with check.assertRaises(PermissionError):
            s.api['evidence'](s.credentials, dict(query, agent_id='another'), **route)
        with check.assertRaises(PermissionError):
            s.api['evidence'](s.credentials, dict(query, target=dict(query['target'], source_ref='other')), **route)
        with check.assertRaises(ValueError):
            s.ask(['m0'], s.mail, known=t(29))
        with at(30):
            with check.assertRaises(PermissionError):
                s.ask(['e0', 'm0'], s.mail, known=t(10))
            with check.assertRaises(PermissionError):
                s.api['evidence_at_use'](s.credentials, query, answer, **route)
        s.client.revoke(s.mail)
        with check.assertRaises(PermissionError):
            s.apply(s.mail, row, NOTICE)
        with check.assertRaises(PermissionError):
            s.api['evidence_at_use'](s.credentials, query, answer, **route)
        assert not s.ask(['m0', 'e0']).complete


def isolation():
    from tests.K07.fixture import scene, NOTICE, start
    from jsonschema import ValidationError
    with scene() as s:
        s.event_read()
        s.announce(s.mail, 'm0', 16)
        headers, target = s.connect(agent='other', field='headers.subject')
        row = s.observation(headers, 'm0', 2, {'headers': {'subject': 'notice'}})
        s.apply(headers, row, NOTICE)
        s.apply(target, s.observation(target, 'e0', 7, {'start': start(14)}))
        other = s.ask(['m0', 'e0'], headers, target=target)
        assert 'author_zone' not in str(other.replies) and 'organizer' not in str(other.replies)
        assert [c['values'] for c in other.claims] == [{'headers': {'subject': 'notice'}}]
        assert s.ask(['m0', 'e0'], s.mail).claims[0]['values'] == {'body': {'start': start(16)}}
        with check.assertRaises(PermissionError):
            s.ask(['m0', 'e0'], s.mail, target=target)
        with check.assertRaises(ValidationError):
            s.apply(headers, dict(row, values={'headers': {'author_zone': 'Asia/Seoul'}}), NOTICE)
        replacement, _ = s.connect()
        assert not s.ask(['m0', 'e0'], replacement).complete
        s.allowed.pop(s.mail['parent_id'])
        with check.assertRaises(PermissionError):
            s.ask(['m0', 'e0'], s.mail)


def task_gate():
    from tests.K07.fixture import scene, t, EVENT, request
    from datetime import datetime
    from server.gates import stop
    with scene() as s:
        s.event_read()
        with check.assertRaises(PermissionError):
            s.ask(['e0'], task='work')
        def verify(tx, device, task, target, purpose):
            if (task, target['source_ref'], purpose) == ('work', EVENT, 'compare'):
                return datetime.fromisoformat(t(15))
        s.registry.delegations['evidence'] = verify
        with check.assertRaises(PermissionError):
            s.ask(['e0'], task='different')
        answer = s.ask(['e0'], task='work')
        assert answer.complete and answer.replies[0]['valid_until'] == t(15)
        assert 'opportunity_id' not in answer.replies[0]
        grant_id = s.event['grant_id']
        with s.api['authenticated'](s.credentials, account_id=s.event['account_id'], agent_id='career',
                                    grant_id=grant_id) as (tx, _):
            stop(tx, 'work')
        with check.assertRaises(PermissionError):
            s.api['evidence_at_use'](s.credentials, request(s.client,s.event,['e0'],task='work'), answer,
                                     grant_id=grant_id)


def conflict_and_interval():
    from datetime import datetime
    from tests.K07.fixture import scene, at, t, EVENT, start
    from server.evidence.store import Notice
    with scene() as s:
        s.event_read()
        s.announce(s.mail, 'm0', 16)
        extra, _ = s.connect('other-mail')
        with at(12):
            s.announce(extra, 'm1', 17, notice=Notice(EVENT, 'other-sender'), previous=s.mail, until=t(14))
            result = s.ask(['m0','m1','e0'], s.mail, extra)
            assert len(result.claims) == 2 and not result.complete
            assert result.replies[0]['conflicts'] == ['announcement.start']
            assert result.observed_states[0]['values']['start'] == start(14)
            assert datetime.fromisoformat(result.replies[0]['valid_until']) == datetime.fromisoformat(t(14))
        with at(14):
            result = s.ask(['m0','m1','e0'], s.mail, extra)
            assert [c['speaker'] for c in result.claims] == ['organizer']
            assert not result.replies[0]['conflicts'] and 'missing_read' in result.replies[0]['unknowns']
        s.event_read('e1', 8, 16)
        with check.assertRaises(ValueError):
            s.event_read('changed', 8, 17)
        with check.assertRaises(ValueError):
            s.event_read('late', 6, 14)
        with check.assertRaises(ValueError):
            s.event_read('m0', 9, 17)
        assert s.ask(['e1'], revision=8).complete


def invalid_reads():
    from tests.K07.fixture import scene, NOTICE, start
    with scene() as s:
        observation = s.observation(s.mail, 'incomplete', 2, {'body': {'start': start(16)}})
        for changes in (dict(gaps=['history_missing']), dict(coverage='partial')):
            with check.assertRaises(ValueError):
                s.apply(s.mail, dict(observation, **changes), NOTICE)
        with check.assertRaises(PermissionError):
            s.apply(s.mail, dict(observation, consent_version=999), NOTICE)
        with check.assertRaises(PermissionError):
            s.apply(s.mail, dict(observation, source_ref='mail-3'), NOTICE)
        assert not s.ask(['incomplete'], s.mail).claims


def correction_order():
    from tests.K07.fixture import scene, at
    with scene() as s:
        s.event_read()
        revised, _ = s.connect('mail-3')
        separate, other_target = s.connect(purpose='archive')
        s.announce(separate, 'archive', 16)
        s.announce(revised, 'new', 17, previous=s.mail)
        with at(11):
            s.announce(revised, 'newer-read', 17, previous=s.mail)
            answer = s.ask(['new', 'newer-read', 'e0'], revised)
            assert answer.complete and len(answer.claims) == 1
            s.api['forget_evidence'](s.credentials, account_id=revised['account_id'], agent_id='career',
                                     grant_id=revised['grant_id'], evidence_id=answer.claims[0]['evidence_id'])
        with at(12):
            s.announce(s.mail, 'old-delivered-last', 16)
            assert not s.ask(['old-delivered-last','e0'], s.mail).claims
            assert len(s.ask(['archive'], separate, target=other_target).claims) == 1


def forget_one_field():
    from tests.K07.fixture import scene, NOTICE
    with scene() as s:
        s.event_read()
        headers, _ = s.connect(field='headers')
        fields = dict(headers=dict(subject='temporary', author_zone='Asia/Seoul'))
        row = s.observation(headers, 'h0', 2, fields)
        s.apply(headers, row, NOTICE)
        first = s.ask(['h0','e0'], headers)
        assert first.complete and len(first.claims) == 2
        subject, = [c for c in first.claims if c['source_field'] == 'headers.subject']
        s.api['forget_evidence'](s.credentials, account_id=headers['account_id'], agent_id='career',
                                 grant_id=headers['grant_id'], evidence_id=subject['evidence_id'])
        assert s.apply(headers, row, NOTICE)['outcome'] == 'duplicate'
        s.apply(headers, dict(row, read_id='h1', delivery_id='new'), NOTICE)
        for key in ('h0', 'h1'):
            result = s.ask([key,'e0'], headers)
            assert [c['values'] for c in result.claims] == [{'headers': {'author_zone': 'Asia/Seoul'}}]
            assert 'temporary' not in str(result.replies)
            assert not result.complete and 'incomplete_fields' in result.replies[0]['unknowns']


def later_proof():
    from tests.K07.fixture import scene, at, t
    with scene() as s:
        revised, _ = s.connect('mail-3')
        unrelated, _ = s.connect('mail-4')
        s.event_read()
        s.announce(s.mail, 'original', 16)
        s.announce(revised, 'new', 17)
        assert not s.ask(['e0', 'original', 'new'], s.mail, revised).complete
        with at(11):
            with check.assertRaises(ValueError):
                s.announce(revised, 'new', 17, previous=s.mail)
            s.announce(revised, 'proof', 17, previous=s.mail)
            assert not s.ask(['original', 'e0'], s.mail).claims
            assert s.ask(['original', 'e0'], s.mail, known=t(10)).complete
            with check.assertRaises(ValueError):
                s.announce(revised, 'different', 17, previous=unrelated)
            assert s.ask(['proof', 'e0'], s.mail, revised).complete


def expires_while_applying():
    from types import SimpleNamespace
    from datetime import datetime
    from unittest.mock import patch
    from tests.K07.fixture import scene, t
    with scene() as s:
        vault = s.registry.google.vault
        encrypt = vault.encrypt
        with patch('server.evidence.store.now') as clock:
            clock.return_value = datetime.fromisoformat(t(10))

            def delayed(data):
                clock.return_value = datetime.fromisoformat(t(30))
                return encrypt(data)

            with (patch.object(s.registry.google, 'vault', SimpleNamespace(encrypt=delayed)),
                  check.assertRaises(PermissionError)):
                s.event_read()
        assert not s.ask(['e0']).observed_states


if __name__ == '__main__':
    if len(sys.argv) > 1:
        from tests.K04.fixture import run
        run(permissions, isolation, task_gate, conflict_and_interval, invalid_reads,
            correction_order, forget_one_field, later_proof, expires_while_applying)
    else:
        with cluster():
            compose('run', '--no-deps', '--rm', '-T', 'worker', 'python', '-m', 'tests.K07.negative', 'inside')
