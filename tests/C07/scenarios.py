from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
import sys
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from server import gates
from server.dispatch import assignment
from server.google.change import wire
from server.responses.current import Stale
from server.state import StaleAssignment, now
from tests.C07.setup import approved


def sync(stage):
    print(stage, flush=True)
    assert input() == 'continue'


def run(name, url):
    with approved(name, url) as (registry, client, scope, write, value, additional):
        dispatch = registry.policies['dispatch_calendar']
        task, identity = value['task_id'], value['approval_id']
        api = '/v1/tasks/' + task
        approval = api + '/steps/move/approval'

        def execute(worker='first'):
            return dispatch((client.credential,), task, identity, worker_id=worker, additional_mail=additional)

        sync('approved')
        if name in ('edge', 'expired', 'early', 'final_expiry'):
            seconds = {'edge': 599, 'final_expiry': 599, 'expired': 600, 'early': 60}[name]
            os.environ['HEARTS_NOW'] = (now() + timedelta(seconds=seconds)).isoformat()
        check = TestCase()
        if name == 'withdraw_share':
            client.revoke(dict(grant_id=value['change']['notification_grants']['guest-1'],
                               account_id=scope.account_id, agent_id=scope.agent_id))
            with check.assertRaises(PermissionError):
                execute()
            return
        if name in ('expired', 'early', 'stop', 'cancel', 'revoke', 'dependency', 'narrow'):
            if name == 'dependency':
                with registry.database.transaction(scope) as tx:
                    gates.cancel(tx, assignment.latest(tx, task, 'scope')[0]['operation_key'])
            if name == 'stop':
                client.call(api + '/stop', client.call(api)['stop_request'])
            if name == 'cancel':
                with registry.database.transaction(scope) as tx:
                    gates.cancel(tx, value['operation_key'])
            if name == 'revoke':
                client.revoke(write)
            with check.assertRaises((Stale, PermissionError)):
                execute()
            return
        if name == 'atomic':
            # Simulate a failure between the conditional operation claim and
            # the hold. Neither the lease nor the reservation may survive.
            with patch('server.cost._reserve', side_effect=RuntimeError):
                with check.assertRaises(RuntimeError):
                    execute()
            with registry.database.transaction(scope) as tx:
                for table in ('prevention.calendar_claim', 'prevention.cost_entry'):
                    assert not tx.connection.execute('SELECT 1 FROM ' + table).fetchone()
                assert assignment.latest(tx, task, 'move')[0]['state_revision'] == 1
            return
        if name == 'budget':
            assert execute().status == 'funding_unavailable'
            with registry.database.transaction(scope) as tx:
                assert not tx.connection.execute('SELECT 1 FROM prevention.calendar_claim').fetchone()
                assert tx.connection.execute('SELECT skipped,dispatched FROM prevention.cost_entry').fetchall() == [
                    (True, False)]
                assert assignment.latest(tx, task, 'move')[0]['state_revision'] == 1
            client.call(approval, expected=409)
            return
        if name in ('control', 'stale_worker'):
            ticket = dispatch._claim((client.credential,), task, identity, 'one', additional)
            if name == 'control':
                with registry.database.transaction(scope) as tx:
                    previous, handler, worker, until = assignment.latest(tx, task, 'move')
                    tx._retire(previous)
                    successor = dict(previous, control_holder='manual', state_revision=previous['state_revision'] + 1)
                    tx._append(successor, handler, worker)
            else:
                os.environ['HEARTS_NOW'] = (now() + timedelta(seconds=31)).isoformat()
                other = registry.database.claim(scope, handler='calendar.change', worker_id='two',
                                                lease=timedelta(minutes=1))
                assert other['assignment_revision'] > ticket.steps[-1]['assignment_revision']
            with check.assertRaises(StaleAssignment):
                dispatch._record((client.credential,), ticket)
            return
        if name == 'page_stop':
            transport = registry.policies['google_read'].transport
            page = transport.request

            def stop_after_page(binding, cursor, send):
                result = page(binding, cursor, send)
                if binding.operation == 'body':
                    client.call(api + '/stop', client.call(api)['stop_request'])
                return result

            with patch.object(transport, 'request', side_effect=stop_after_page), check.assertRaises(PermissionError):
                execute()
            return
        if name in ('stopped_after_record', 'final_expiry'):
            send = dispatch._send

            def stop_then_send(creds, ticket, connection):
                with registry.database.transaction(scope) as tx:
                    assert tx.connection.execute("""SELECT attempt_id FROM prevention.record
                        WHERE kind='send' AND subject=%s""", (value['operation_key'],)).fetchall() == [
                        (ticket.call.attempt_id,)]
                if name == 'final_expiry':
                    sync('recorded')
                    os.environ['HEARTS_NOW'] = (now() + timedelta(seconds=1)).isoformat()
                else:
                    client.call(api + '/stop', client.call(api)['stop_request'])
                return send(creds, ticket, connection)

            denied = Stale if name == 'final_expiry' else PermissionError
            with patch.object(dispatch, '_send', side_effect=stop_then_send), check.assertRaises(denied):
                execute()
            return
        if name in ('late_mail', 'namesakes'):
            connect = wire.connect

            @contextmanager
            def late_change(*args):
                with connect(*args) as ready:
                    sync('connected')
                    yield ready

            with patch.object(wire, 'connect', side_effect=late_change):
                result = execute()
        elif name in ('precondition', 'late_scope'):
            record = dispatch._record
            check_access = wire.check_access

            def edit_after_read(*args):
                sync('checked')
                return record(*args)

            def revoke_during_read(*args):
                check_access(*args)
                sync('checked')

            race = (patch.object(dispatch, '_record', side_effect=edit_after_read) if name == 'precondition'
                    else patch.object(wire, 'check_access', side_effect=revoke_during_read))
            with race:
                result = execute()
        elif name == 'race':
            barrier = Barrier(2)

            def compete(worker):
                barrier.wait(5)
                try:
                    return execute(worker)
                except (Stale, StaleAssignment):
                    return None

            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(compete, ['first', 'second']))
            result, = [r for r in results if r]
        else:
            result = execute()
        holds = {'late_mail': 'needs_end', 'namesakes': 'ambiguous_recipient',
                 'provider_denied': 'write_scope', 'late_scope': 'write_scope',
                 'correction': 'needs_end', 'conflict': 'notice_conflict', 'unauthorized': 'notice_scope',
                 'attendees': 'attendees_changed', 'partial': 'partial_attendees'}
        if name in holds:
            assert result.status == holds[name] and not result.attempt_id
            if name == 'namesakes':
                assert '동명이인' in result.question
            if name in ('correction', 'late_mail'):
                assert '17:00' in result.question and '종료 시간' in result.question and '18:00' not in result.question
            if name == 'conflict':
                assert '어느 공지' in result.question
            if name == 'unauthorized':
                assert result.question is None
            client.call(approval, expected=409)
            assert any(s['wait_reason'] == result.status for s in client.call(api)['steps'])
            return
        assert result.status == {'precondition': 'precondition_failed', 'redirect': 'redirect_blocked',
                                 'lost': 'unconfirmed'}.get(name, 'received')
        if name == 'occurrence':
            from tests.replay import request
            local = 'http://%s:%s' % wire.destination(registry)
            sibling = request(local, '/calendar?target=demo-calendar/cal-43')
            assert sibling['source_revision'] == 1 and sibling['values']['start'] == '2027-01-19T14:00:00+09:00'
            assert not hasattr(result, 'accepted')
        with TestCase().assertRaises(Stale):
            execute()
        client.call(approval, expected=409)
        with registry.database.transaction(scope) as tx:
            step = assignment.latest(tx, task, 'move')[0]
            assert step['state'] == 'pending' and step['attempt_id'] == result.attempt_id
            for key in ('check', 'scope'):
                assert assignment.latest(tx, task, key)[0]['state'] == 'succeeded'
            assert tx.connection.execute("""SELECT subject,approval_id,attempt_id FROM prevention.record
                WHERE kind='send' AND subject=%s""", (value['operation_key'],)).fetchall() == [
                (value['operation_key'], identity, result.attempt_id)]
            assert tx.connection.execute('SELECT dispatched FROM prevention.cost_entry').fetchall() == [(True,)]
            history = tx.connection.execute("""SELECT outcome FROM access_history
                WHERE operation='calendar' AND fields=%s""", (['start', 'end'],)).fetchall()
            expected = {'received': 'succeeded', 'unconfirmed': 'unknown'}.get(result.status, 'failed')
            assert history == [(expected,)]


if __name__ == '__main__':
    run(*sys.argv[1:])
