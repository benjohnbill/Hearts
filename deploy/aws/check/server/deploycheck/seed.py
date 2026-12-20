"""Schedule one synthetic step: python -m server.deploycheck.seed check-a TASK [delay seconds]."""
import sys
from datetime import UTC, datetime, timedelta

from server.deploycheck.module import HANDLER, SCOPES, STEP, envelope
from server.state import Database

user, task = sys.argv[1:3]
wake = datetime.now(UTC) + timedelta(seconds=int(sys.argv[3]) if len(sys.argv) > 3 else 0)
scope = SCOPES[user]
with Database().transaction(scope) as tx:
    tx.schedule(dict(envelope(scope, 'compare'), handoff='H07', task_id=task, step_id=STEP,
                     operation_key='check-' + task, state_revision=1, assignment_revision=1, state='waiting',
                     checkpoint='scheduled', control_holder=scope.agent_id, wait_reason='due',
                     next_check=wake.isoformat()), handler=HANDLER)
print('scheduled', task)
