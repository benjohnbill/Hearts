"""No execution process. The first fresh worker sees the durable K10 veto."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
import os
import sys
from time import monotonic
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import psycopg

from contracts import core
from server import gates
from server.bootstrap import discover
from server.state import now
from tests.K04.fixture import Client, fixture, route
from tests.K10.attempts import approval


@contextmanager
def scene():
    with fixture() as (registry, client):
        client.login(str(uuid4()))
        grant = client.connect()['grants'][1]
        creds = (client.credential,)
        task = str(uuid4())
        with registry.policies['authenticated'](creds, **route(grant)) as (tx, device):
            base = dict(contract_version='1.2.0', required_extensions=[], roles=['owner'],
                        owner_id=tx.scope.owner_id, requester_id=tx.scope.requester_id,
                        agent_id=tx.scope.agent_id, device_session=device, grant=grant['grant'])
            for step, state in [('done', 'succeeded'), ('queued', 'waiting')]:
                progress = dict(base, handoff='H07', task_id=task, step_id=step, operation_key=step,
                                assignment_revision=1, state_revision=1, checkpoint='check',
                                control_holder='owner', state=state, wait_reason=None,
                                next_check=now().isoformat() if step == 'queued' else None)
                if step == 'done':
                    progress['attempt_id'] = 'prior'
                tx.schedule(progress, handler='synthetic')
                registry.policies['bind_progress'](tx, task, step, grant['grant_id'])
            gates.bind(tx, task, 'queued')
            finding = dict(verified_at=now().isoformat(), verdict='verified', request_outcome='applied',
                           expected_result='updated_state', receipt_ref='private-reference',
                           actor_evidence=None, effect_count_evidence=None, remaining_steps=[],
                           unknown_reasons=dict(actor='unknown', effect_count='unknown'))
            result = dict(base, handoff='H08', task_id=task, operation_key='done', step_id='done',
                          attempt_id='prior', state_revision=1, **finding)
            authority = dict(base, grants=[grant['grant']], device_sessions=[device],
                             purposes={'H08': ['compare']},
                             result_disclosures={(task, 'done', 'done', 'prior', 1): finding})
            record = registry.policies['record_result']
            record(tx, result, session=device, authority=authority)
            record(tx, result, session=device, authority=authority)
            with TestCase().assertRaises(PermissionError):
                record(tx, dict(result, verdict='unmet'), session=device, authority=authority)
            altered = dict(finding, effect_count_evidence=dict(count=1, evidence_id='history'))
            authority['result_disclosures'][(task, 'done', 'done', 'prior', 1)] = altered
            with TestCase().assertRaises(ValueError):
                record(tx, dict(result, **altered), session=device, authority=authority)
        yield registry, client, grant, tx.scope, '/v1/tasks/' + task, dict(base, task_id=task)


def one_minute_probe():
    with scene() as (registry, client, grant, scope, path, body):
        assert client.call('/v1/cost?' + urlencode(route(grant)))['funding'] == 'unknown'
        registry.policies.pop('account_transport')
        findings = client.call(path + '/evidence')
        result, = findings['results']
        assert result['verdict'] == 'verified' and 'private-reference' not in str(findings)
        issue = dict(report_id=str(uuid4()), category='execution_unavailable')
        assert client.call(path + '/issues', issue)['outcome'] == 'received'
        assert client.call(path + '/issues', issue)['outcome'] == 'duplicate'
        client.call(path + '/issues', dict(issue, category='other'), expected=409)
        client.call(path + '/issues', dict(issue, detail='excluded'), expected=422)
        task = body['task_id']
        stamp = now()
        for tick in range(2):
            os.environ['HEARTS_NOW'] = (stamp + timedelta(minutes=tick)).isoformat()
            start = monotonic()
            status = client.call(path)
            assert status['stopped'] == bool(tick) and status['unfinished'] == ['queued']
            reply = client.call(path + '/stop', body)
            assert core.stop_recorded_at(reply, task) == stamp
            assert reply['outcome'] == ('duplicate' if tick else 'received')
            assert client.call(path)['stop'] == reply['confirmation']
            assert monotonic() - start <= 5
        assert client.call(path + '/evidence') == findings
        assert client.call(path + '/steps/done')['state'] == 'succeeded'
        recovered = discover().database
        assert recovered.claim(scope, handler='synthetic', worker_id='new', lease=timedelta(minutes=1)) is None
        with recovered.transaction(scope) as tx:
            with TestCase().assertRaises(PermissionError):
                gates.dispatch(tx, approval(tx, task, 'queued', at=now()), 'would-send')
            assert not tx.connection.execute("SELECT 1 FROM prevention.record WHERE kind='send'").fetchone()
            gates.require_active(tx, 'independent', 'other')
        assert not client.provider.arrivals


def concurrent():
    with scene() as (_, client, grant, scope, path, body):
        def send(_):
            return client.call(path + '/stop', body, headers=[('X-Device-Session', client.credential)], origin=None)
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(send, range(4)))
        assert sum(r['outcome'] == 'received' for r in replies) == 1
        assert len({core.stop_recorded_at(r, body['task_id']) for r in replies}) == 1


def denied():
    with scene() as (_, client, grant, scope, path, body):
        other = Client(client.port, client.provider)
        other.login('different-owner')
        other.call(path, expected=403)
        other.call(path + '/stop', body, expected=403)
        for key in ('agent_id', 'device_session', 'task_id', 'owner_id'):
            client.call(path + '/stop', dict(body, **{key: 'other'}), expected=403)
        client.call(path + '/stop', dict(body, grant=dict(body['grant'], purpose='other')), expected=403)
        client.call(path + '/stop', body, origin='https://other.invalid', expected=403)
        assert not client.call(path)['stopped']
        client.revoke(grant)
        client.call(path + '/evidence', expected=403)
        redacted = client.call(path)
        assert redacted['restricted'] and not redacted['steps']
        assert 'source_ref' not in str(redacted)
        assert client.call(path + '/issues', dict(report_id=str(uuid4()), category='other'))['outcome'] == 'received'
        assert core.stop_recorded_at(client.call(path + '/stop', redacted['stop_request']), body['task_id'])


def mixed_routes():
    with scene() as (registry, client, grant, scope, path, body):
        other = client.connect('work', agent='other')['grants'][1]
        task = body['task_id']
        with registry.policies['authenticated']((client.credential,), **route(other)) as (tx, device):
            extra = dict(body, agent_id='other', grant=other['grant'], handoff='H07', step_id='elsewhere',
                         operation_key='second', assignment_revision=1, state_revision=1, checkpoint='check',
                         control_holder='owner', state='waiting', wait_reason=None, next_check=now().isoformat())
            tx.schedule(extra, handler='synthetic')
            registry.policies['bind_progress'](tx, task, 'elsewhere', other['grant_id'])
            second = tx.scope
        assert len(client.call(path)['steps']) == 3
        client.revoke(other)
        assert len(client.call(path)['steps']) == 2 and len(client.call(path + '/evidence')['results']) == 1
        assert core.stop_recorded_at(client.call(path + '/stop', body), task)
        with registry.database.transaction(second) as tx:
            assert not tx.connection.execute('SELECT 1 FROM step_state WHERE wake_at IS NOT NULL').fetchone()
            tx.schedule(dict(extra, step_id='late'), handler='synthetic')
        assert registry.database.claim(second, handler='synthetic', worker_id='new',
                                       lease=timedelta(minutes=1)) is None


def held_claim():
    with scene() as (registry, client, grant, scope, path, body):
        # Hold the worker's step row until the stopper has taken the task gate.
        from threading import Event
        locked = Event()
        original = gates.stop

        def signal(tx, task):
            result = original(tx, task)
            locked.set()
            return result

        with patch.object(gates, 'stop', signal), ThreadPoolExecutor(1) as pool:
            with registry.database.transaction(scope) as tx:
                previous, handler = tx.connection.execute("""SELECT progress,handler FROM step_state
                    WHERE step_id='queued' FOR UPDATE""").fetchone()
                future = pool.submit(client.call, path + '/stop', body)
                assert locked.wait(3)
                tx._retire(previous)
                tx._append(dict(previous, state_revision=2, assignment_revision=2), handler, 'paused')
            assert core.stop_recorded_at(future.result(5), body['task_id'])
        assert not registry.database.claim(scope, handler='synthetic', worker_id='new', lease=timedelta(minutes=1))


def failed_commit():
    with scene() as (registry, client, grant, scope, path, body):
        transaction = registry.database.transaction

        @contextmanager
        def lose_commit(current):
            with transaction(current) as tx:
                yield tx
                if tx.connection.execute("SELECT 1 FROM prevention.record WHERE kind='stop'").fetchone():
                    raise psycopg.OperationalError('simulated loss before commit')

        with patch.object(registry.database, 'transaction', lose_commit):
            error = client.call(path + '/stop', body, expected=503)
            assert 'confirmation' not in error and 'outcome' not in error
        assert not client.call(path)['stopped']
        assert client.call(path + '/stop', body)['outcome'] == 'received'


if __name__ == '__main__':
    if sys.argv[1] == 'positive':
        one_minute_probe()
        concurrent()
        mixed_routes()
    else:
        denied()
        failed_commit()
        held_claim()
    print('control passed, no worker or external requests')
