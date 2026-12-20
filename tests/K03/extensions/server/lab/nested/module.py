"""Synthetic adjacent feature, discovered only on the K03 fixture path."""
import os
from datetime import timedelta

from server.bootstrap import Worker
from tests.K03.examples import SCOPE, STEP, advance, envelope


def access(session, task_id, step_id):
    if session == 'mismatch':
        return SCOPE, dict(envelope('compare'), device_session=session, owner_id='other')
    if session != 'web-1' or (task_id, step_id) != STEP:
        raise PermissionError
    return SCOPE, envelope('compare')


def register(registry):
    def complete(scope, step, worker_id):
        if step['assignment_revision'] == 2:
            os._exit(73)  # Lose the worker immediately after the durable claim.
        with registry.database.transaction(scope) as tx:
            advance(tx, dict(step, state_revision=step['state_revision'] + 1, checkpoint='needs-proof',
                             state='pending', wait_reason='confirmation', next_check=None), worker_id)

    registry.policies['progress'] = access
    registry.delegations['recheck'] = complete
    registry.workers['recheck'] = Worker(lambda: [SCOPE], registry.delegations['recheck'], timedelta(minutes=1))
