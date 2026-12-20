"""Synthetic adjacent feature, discovered only on the K03 fixture path."""
import os
from datetime import timedelta

from server.bootstrap import Worker
from server.state import Database, TraceSink
from tests.K03.examples import SCOPE, STEP, advance, envelope
from tests.K09.wire import Receiver, send


def access(session, task_id, step_id):
    if session == 'mismatch':
        return SCOPE, dict(envelope('compare'), device_session=session, owner_id='other')
    if session not in ('web-1', 'rotated') or (task_id, step_id) != STEP:
        raise PermissionError
    resolved = SCOPE, dict(envelope('compare'), device_session=session)
    if session == 'rotated':
        # Commit the withdrawal after resolving the old envelope, before returning it.
        with Database().transaction(SCOPE) as tx:
            tx.connection.execute('UPDATE fixture_access SET active = false, withdraw = false WHERE withdraw')
    return resolved


def register(registry):
    def resolve(credential):
        if credential in ('authorized-fixture', 'fixture-header'):
            return 'web-1'
        if credential in ('rotation-a', 'rotation-b'):
            return 'rotated'
        if credential == 'fixture-mismatch':
            return 'mismatch'
        if credential == 'fixture-other':
            return 'other'
        raise PermissionError

    def at_use(tx, device, task_id, step_id, record, *, credentials):
        if tx.scope != SCOPE or (task_id, step_id) != STEP or record['device_session'] != device:
            raise PermissionError
        if device != 'rotated':
            return device == 'web-1'
        slots = {'rotation-a': 'header', 'rotation-b': 'cookie'}
        required = {'grant', *(slots[value] for value in credentials)}
        rows = tx.connection.execute('SELECT slot FROM fixture_access WHERE active FOR SHARE')
        if not required.issubset(slot for slot, in rows):
            return False
        # The fixture's restrictive SELECT policy expires this permission at commit.
        tx.connection.execute("SET LOCAL fixture.can_read = 'yes'")
        return True

    def report(record):
        assert record['stage'] == 'execution' and record['cost'] is None
        assert not {'task_id', 'checkpoint', 'operation_key', 'step_id'} & record.keys()
        with Database().transaction(SCOPE) as tx:
            applied = tx.receive_trace(record)
        if applied:
            print('H10 applied', flush=True)
        print('H10 received', flush=True)
        if os.environ.get('DROP_RECEIPT'):
            os._exit(74)  # After the durable insert, before the HTTP response.

    def receive(wire):
        with Receiver(consume=report) as peer:
            send(peer, 'H10', wire, 200)

    def complete(scope, step, worker_id):
        with registry.database.transaction(scope) as tx:
            advance(tx, dict(step, state_revision=step['state_revision'] + 1, checkpoint='needs-proof',
                             state='pending', wait_reason='confirmation', next_check=None), worker_id)
            if step['assignment_revision'] == 2:
                os._exit(73)  # Durable claim, but no committed advancement or trace for it.

    registry.database.trace_sink = TraceSink(lambda: [SCOPE], lambda scope: envelope('aggregate'), receive)

    registry.policies['session'] = resolve
    registry.policies['progress'] = access
    registry.policies['progress_at_use'] = at_use
    registry.delegations['recheck'] = complete
    registry.workers['recheck'] = Worker(lambda: [SCOPE], registry.delegations['recheck'], timedelta(minutes=1))
