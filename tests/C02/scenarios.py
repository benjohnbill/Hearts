"""All decisions below go through the product's K04, C01 and K07 paths."""
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from server.calendar.evidence.module import CalendarEvidence
from server.evidence.store import Notice
from tests.C02.fixture import EVENT, clock, connected, start


check = TestCase()


def forget_mail(registry, creds, request):
    route = dict(account_id=request.account_id, agent_id=request.agent_id, grant_id=request.mail[0])
    with registry.policies['authenticated'](creds, **route) as (tx, _):
        item, = tx.connection.execute('SELECT evidence_id FROM evidence_item WHERE grant_id=%s',
                                      (request.mail[0],)).fetchone()
    registry.policies['forget_evidence'](creds, **route, evidence_id=item)


def run(name, endpoint):
    with connected(endpoint) as (registry, client, grants, old, current):
        service = registry.policies['calendar_evidence']
        creds = (client.credential,)
        apply = registry.policies['apply_observation']

        notice = Notice('other-event' if name == 'unrelated' else EVENT,
                        'organizer', quoted=name == 'quoted')

        def mail(record):
            return apply(creds, record, grant_id=current.mail[0], notice=notice)

        def calendar(record):
            return apply(creds, record, grant_id=current.calendar)

        e0, m0 = service.refresh(creds, old).observations
        assert (m0['read_id'], e0['read_id']) == ('m0', 'e0')
        assert (m0['source_revision'], e0['source_revision']) == (2, 7)
        mail(m0)
        calendar(e0)
        if name == 'abandoned':
            with patch.object(service, '_collect', side_effect=RuntimeError('worker exited')):
                with check.assertRaises(RuntimeError):
                    service.refresh(creds, current)
        print('initial read applied')
        assert input() == 'refresh'
        clock('10:53' if name == 'delayed' else '11:00')
        if name == 'abandoned':
            result = CalendarEvidence(registry).evaluate(creds, current)
            assert result.status == 'gap' and result.reason == 'refresh_expired'
            return
        if name == 'refusal':
            with patch('server.google.read.wire.socket') as network:
                network.create_connection.side_effect = ConnectionRefusedError
                result = service.refresh(creds, current)
            assert result.status == 'gap' and result.reason == 'calendar_read_failed'
            assert service.evaluate(creds, current).status == 'gap'
            return
        if name == 'overlap':
            arrived, release = Event(), Event()
            original = service._collect

            def paused(credentials, request, *args):
                if request == current:
                    arrived.set()
                    assert release.wait(10)
                return original(credentials, request, *args)

            newer = replace(current, generation=3, refresh_id='r2')
            with patch.object(service, '_collect', paused), ThreadPoolExecutor(1) as pool:
                slow = pool.submit(service.refresh, creds, current)
                try:
                    assert arrived.wait(10)
                    e2, m2 = service.refresh(creds, newer).observations
                finally:
                    release.set()
                assert slow.result(10).status == 'superseded'
            mail(m2)
            calendar(e2)
            assert service.evaluate(creds, newer).status == 'mismatch'
            return

        if name == 'delayed':
            # Reserve at 10:53 and let the worker start both reads at 11:00.
            # Late collection cannot extend the round's 15-minute lifetime.
            collect = service._collect

            def resume(*args):
                clock('11:00')
                return collect(*args)

            with patch.object(service, '_collect', resume):
                batch = service.refresh(creds, current)
        else:
            batch = service.refresh(creds, current)
        if name.endswith('_failure'):
            assert batch.status == 'gap' and not batch.observations
            assert batch.reason == name.split('_')[0] + '_read_failed'
            assert service.evaluate(creds, current).status == 'gap'
            assert service.refresh(creds, current).status == 'duplicate'
            assert service.evaluate(creds, old).status == 'superseded'
            return

        e1, m1 = batch.observations
        assert (m1['read_id'], e1['read_id']) == ('m1', 'e1')
        assert e1['source_revision'] == (8 if name == 'fixed' else 7)
        assert service.evaluate(creds, old).status == 'superseded'
        if name == 'stale':
            newer = replace(current, generation=3, refresh_id='r2')
            e2, m2 = service.refresh(creds, newer).observations
            mail(m1)
            calendar(e1)
            assert service.evaluate(creds, current).status == 'superseded'
            assert service.refresh(creds, old).status == 'superseded'
            assert service.evaluate(creds, newer).status == 'waiting'
            mail(m2)
            calendar(e2)
            assert service.evaluate(creds, newer).status == 'mismatch'
            return
        if name == 'forgotten_before_apply':
            forget_mail(registry, creds, current)
            assert not service.pending(creds, current).observations
            assert service.evaluate(creds, current).status == 'gap'
            return
        mail(m1)
        if name in ('unrelated', 'quoted'):
            calendar(e1)
            assert service.evaluate(creds, current).status == 'gap'
            return
        clock('11:02')
        assert service.refresh(creds, current).status == 'duplicate'
        with check.assertRaises(ValueError):
            service.refresh(creds, replace(current, refresh_id='changed'))
        waiting = service.evaluate(creds, current)
        assert waiting.status == 'waiting' and waiting.applied_read_ids == ('m1',)
        assert not waiting.current_start and not waiting.announced_start
        assert calendar(e0)['outcome'] == 'duplicate'
        assert service.evaluate(creds, current).status == 'waiting'
        # Lose all C02 instance state before applying the pending calendar read.
        service = CalendarEvidence(registry)
        assert service.pending(creds, current).observations == batch.observations
        if name in ('repeat', 'changed_checkpoint'):
            print('advance')
            assert input() == 'advanced'
        clock('11:03')
        calendar(e1)
        if name == 'withdrawn':
            client.revoke(grants['body'])
            with check.assertRaises(PermissionError):
                service.evaluate(creds, current)
            with check.assertRaises(PermissionError):
                service.pending(creds, current)
            return
        if name == 'changed_checkpoint':
            grant = grants['calendar']
            changed = registry.policies['google_read'](creds, grant_id=grant['parent_id'],
                                                       aws_grant_id=current.calendar, signal='changed')
            assert changed.observation['read_id'] == 'e2'
            assert service.evaluate(creds, current).status == 'gap'
            return
        if name == 'forgotten':
            forget_mail(registry, creds, current)
            assert service.evaluate(creds, current).status == 'gap'
            return
        if name == 'concurrent':
            with ThreadPoolExecutor(4) as pool:
                statuses = list(pool.map(lambda _: service.evaluate(creds, current).status, range(4)))
            assert statuses.count('mismatch') == 1 and statuses.count('duplicate') == 3
            return
        result = service.evaluate(creds, current)
        if name == 'fixed':
            assert result.status == 'suppressed' and result.reason == 'already_matches'
            assert result.target_revision == 8 and result.current_start == result.announced_start
        else:
            assert result.status == 'mismatch' and result.target_revision == 7
            assert result.current_start == datetime.fromisoformat(start(14))
        assert result.announced_start == datetime.fromisoformat(start(16))
        assert set(result.applied_read_ids) == {'m1', 'e1'} and result.evidence_ids
        minute = '08' if name == 'delayed' else '09'
        assert result.valid_until == datetime.fromisoformat(f'2027-01-11T11:{minute}:00+09:00')
        assert calendar(e1)['outcome'] == 'duplicate'
        assert mail(m0)['outcome'] == 'duplicate'
        assert CalendarEvidence(registry).evaluate(creds, current).status == 'duplicate'
        assert service.refresh(creds, old).status == 'superseded'
        if name == 'repeat':
            newer = replace(current, generation=3, refresh_id='r2')
            e2, m2 = service.refresh(creds, newer).observations
            mail(m2)
            calendar(e2)
            assert service.evaluate(creds, newer).status == 'duplicate'


if __name__ == '__main__':
    run(*sys.argv[1:])
