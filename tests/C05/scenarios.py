"""Real K04 HTTP, K07 evidence, PostgreSQL, K06 control and K10 gates."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import sys
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from jsonschema import ValidationError

from contracts import core, handoffs
from server import gates
from server.access.sessions import sign_in
from server.bootstrap import discover
from server.delegation import plan
from server.delegation.intent import operation, Clarify
from server.responses.current import Stale
from server.state import now
from server.evidence.store import Notice
from tests.C02.fixture import EVENT, clock, connected, start
from tests.C02.scenarios import forget_mail
from tests.K04.fixture import Client


check = TestCase()


def accept(card, identity):
    envelope = plan.envelope(card, {})
    return dict(envelope, handoff='H04', respondent_id=card['owner_id'], response_id=identity,
                responded_at=now().isoformat(), proposal_id=card['proposal_id'],
                proposal_revision=card['proposal_revision'], response='accept', scope='goal')


def competing(registry, client, path, card):
    device, credential = sign_in(registry.database, card['owner_id'], now() + timedelta(hours=1))
    other = client.call(path, headers=[('X-Device-Session', credential)], origin=None)
    assert device == other['device_session'] != card['device_session']
    barrier = Barrier(2)

    def send(request):
        session, data = request
        barrier.wait(5)
        return client.call(path + '/responses', data, headers=[('X-Device-Session', session)], origin=None)

    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(send, [(client.credential, accept(card, 'one')), (credential, accept(other, 'two'))]))
    assert sorted(r['outcome'] for r in replies) == ['duplicate', 'received']
    assert replies[0]['task_id'] == replies[1]['task_id']
    return replies[0]['task_id']


def approval(card, body, move):
    link = {k: move[k] for k in ('step_id', 'operation_key', 'operation_revision', 'intent')}
    terms = plan.envelope(card, {})
    terms['grant'] = dict(terms['grant'], purpose='change')
    return dict(terms, **link, handoff='H06', task_id=body['task_id'],
                proposal_id=card['proposal_id'], proposal_revision=card['proposal_revision'],
                approval_id='test-only', approver_id=card['owner_id'], approved_at=now().isoformat(),
                expires_at=(now() + timedelta(minutes=3)).isoformat(), scope='displayed_change',
                change=card['change'], evidence=card['evidence'])


def invalid(tx, card, body, move):
    for bad in ('cycle', 'unknown', 'dangling'):
        altered = deepcopy(body)
        if bad == 'unknown':
            altered['steps'][0]['action'] = 'unknown'
        else:
            altered['steps'][0]['depends_on'] = ['move' if bad == 'cycle' else 'missing']
        with check.assertRaises(ValidationError):
            plan.validate(altered)
    receipt = approval(card, body, move)
    plan.check_approval(tx, body, card, receipt)
    altered = deepcopy(body)
    next(s for s in altered['steps'] if s['step_id'] == 'move')['arguments']['end'] = start(18)
    with check.assertRaises(Stale):
        plan.check_approval(tx, altered, card, receipt)
    for field, value in [('proposal_revision', 2), ('operation_revision', 2), ('operation_key', 'other'),
                         ('expires_at', now().isoformat()), ('evidence', []),
                         ('scope', 'other'), ('grant', dict(receipt['grant'], valid_from=start(12))),
                         ('change', dict(card['change'], target_revision=9))]:
        with check.assertRaises(Stale):
            plan.check_approval(tx, body, card, dict(receipt, **{field: value}))


def identity(database, scope, card, move):
    args = card['opportunity_id'], ['calendar.change', EVENT], card['change']
    with database.transaction(scope._replace(agent_id='another-agent')) as tx:
        same = operation(tx, *args, intent='single_total')
        assert same['operation_key'] == move['operation_key']
        gates.bind(tx, 'another-task', same['operation_key'])
        extra = operation(tx, *args, intent='explicit_additional', addition='authorized-second')
        assert extra['operation_key'] != same['operation_key']
        assert operation(tx, *args, intent='explicit_additional', addition='authorized-second') == extra
        for unclear in (None, 'explicit_additional'):
            with check.assertRaises(Clarify):
                operation(tx, *args, intent=unclear)
        with check.assertRaises(Clarify):
            operation(tx, *args, intent='single_total', addition='')
        changed = dict(card['change'], after=dict(start=start(16), end=start(18)))
        corrected = operation(tx, *args[:2], changed, intent='single_total', replaces=1)
        assert corrected['operation_revision'] == 2 and corrected['operation_key'] == move['operation_key']
        with check.assertRaises(Stale):
            operation(tx, *args, intent='single_total', replaces=1)


def run(name, endpoint):
    with connected(endpoint) as (registry, client, grants, _, request):
        creds = (client.credential,)
        clock('11:00')
        event, notice = registry.policies['calendar_evidence'].refresh(creds, request).observations
        apply = registry.policies['apply_observation']
        apply(creds, notice, grant_id=request.mail[0], notice=Notice(EVENT, 'organizer'))
        apply(creds, event, grant_id=request.calendar)
        card = registry.policies['calendar_decision'].decide(creds, request)
        path = '/v1/proposals/' + card['proposal_id']
        submit = path + '/responses'
        assert client.call(path) == card
        answer = accept(card, 'first')
        auth = dict(account_id=request.account_id, agent_id=request.agent_id, grant_id=request.calendar)
        with registry.policies['authenticated'](creds, **auth) as (tx, _):
            scope = tx.scope
            assert not tx.connection.execute('SELECT 1 FROM delegated_task').fetchone()
        if name == 'refused':
            client.call(submit, dict(answer, response='reject_once', scope='displayed_change'))
            client.call(submit, accept(card, 'too-late'), expected=409)
            with registry.database.transaction(scope) as tx:
                assert not tx.connection.execute('SELECT 1 FROM delegated_task').fetchone()
            return
        if name == 'rollback':
            with patch.dict(registry.policies, bind_progress=lambda *args: (_ for _ in ()).throw(Stale())):
                client.call(submit, answer, expected=409)
            with registry.database.transaction(scope) as tx:
                for table in ('delegated_task', 'prevention.intended_effect', 'step_state', 'operation_gate',
                              'prevention.proposal_response', 'prevention.response_receipt'):
                    assert not tx.connection.execute('SELECT 1 FROM ' + table).fetchone()
            assert client.call(path) == card
        if name == 'corrected':
            client.call(submit, dict(answer, response='edit', scope='displayed_change', correction={'end': start(18)}))
            client.call(submit, accept(card, 'stale'), expected=409)
            card = client.call(path)
            answer = accept(card, 'corrected')
        if name == 'race':
            task = competing(registry, client, path, card)
        else:
            receipt = client.call(submit, answer)
            assert receipt['outcome'] == 'received'
            task = receipt['task_id']
        repeat = client.call(submit, answer)
        assert repeat['outcome'] == 'duplicate' and repeat['task_id'] == task
        api = '/v1/tasks/' + task
        body = client.call(api + '/plan')
        handoffs.validate('H05', body)
        assert body['task_id'] == task and body['goal'] == 'move_occurrence'
        move, = [s for s in body['steps'] if s['action'] == 'calendar.change']
        assert move['depends_on'] == ['check', 'scope'] and move['arguments'] == card['change']['after']
        assert move['intent'] == 'single_total' and move['operation_revision'] == 1
        assert all(s['expected_result'] for s in body['steps'])
        status = client.call(api)
        assert len(status['steps']) == 4 and all(s['checkpoint'] == 'planned' for s in status['steps'])
        assert {s['step_id'] for s in status['steps'] if s['next_check']} == {'check', 'scope'}
        db = discover().database
        with db.transaction(scope) as tx:
            assert tx.connection.execute('SELECT task_id FROM delegated_task').fetchall() == [(task,)]
            assert tx.connection.execute('SELECT count(*) FROM step_state').fetchone() == (4,)
            assert not tx.connection.execute("SELECT 1 FROM prevention.record WHERE kind='send'").fetchone()
        if name == 'independent':
            lease = timedelta(minutes=1)
            held = db.claim(scope, handler='calendar.read', worker_id='one', lease=lease)
            other = db.claim(scope, handler='calendar.read', worker_id='two', lease=lease)
            assert {held['step_id'], other['step_id']} == {'check', 'scope'}
            assert db.claim(scope, handler='calendar.change', worker_id='three', lease=lease) is None
            assert db.claim(scope, handler='calendar.read', worker_id='three', lease=lease) is None
        if name == 'identity':
            identity(db, scope, card, move)
            client.call(api + '/plan', expected=409)
            with db.transaction(scope) as tx, check.assertRaises(Stale):
                plan.check_approval(tx, body, card, approval(card, body, move))
        if name == 'invalid':
            with db.transaction(scope) as tx:
                invalid(tx, card, body, move)
        if name == 'refresh':
            newer = replace(request, generation=request.generation + 1, refresh_id='fresh')
            new_event, new_mail = registry.policies['calendar_evidence'].refresh(creds, newer).observations
            apply(creds, new_mail, grant_id=request.mail[0], notice=Notice(EVENT, 'organizer'))
            client.call(api + '/plan', expected=409)
            client.call(submit, answer, expected=409)
            apply(creds, new_event, grant_id=request.calendar)
            assert client.call(api + '/plan') == body
            assert client.call(submit, answer) == repeat
            assert registry.policies['calendar_decision'].decide(creds, newer) is None
        if name == 'withdrawn':
            client.revoke(grants['body'])
            client.call(api + '/plan', expected=403)
            client.call(submit, answer, expected=403)
            assert db.claim(scope, handler='calendar.read', worker_id='new', lease=timedelta(minutes=1)) is None
            with db.transaction(scope) as tx:
                assert tx.connection.execute('SELECT sealed FROM delegated_task').fetchone() == (None,)
        if name == 'forgotten':
            forget_mail(registry, creds, request)
            client.call(api + '/plan', expected=409)
        if name == 'stop':
            outsider = Client(client.port, client.provider)
            outsider.login('other')
            outsider.call(api + '/plan', expected=403)
            reply = client.call(api + '/stop', status['stop_request'])
            assert core.stop_recorded_at(reply, task) == now()
            assert client.call(api)['stopped']
            assert not db.claim(scope, handler='calendar.read', worker_id='new', lease=timedelta(minutes=1))
            with db.transaction(scope) as tx:
                with check.assertRaises(PermissionError):
                    gates.dispatch(tx, approval(card, body, move), 'not-sent')
                assert not tx.connection.execute("SELECT 1 FROM prevention.record WHERE kind='send'").fetchone()


if __name__ == '__main__':
    run(*sys.argv[1:])
