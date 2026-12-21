"""Lease the H05 dependencies and effect together. Verification remains asleep."""
from datetime import timedelta

from server import gates
from server.delegation import plan
from server.state import StaleAssignment, now


def latest(tx, task, step):
    row = tx.connection.execute('''SELECT progress,handler,worker_id,wake_at FROM step_state
        WHERE task_id=%s AND step_id=%s ORDER BY state_revision DESC LIMIT 1 FOR UPDATE''',
        (task, step)).fetchone()
    if not row:
        raise StaleAssignment
    return row


def dependencies(tx, body):
    for step in body['steps']:
        if step['step_id'] in ('check', 'scope'):
            gates.require_active(tx, body['task_id'], step['operation_key'])


def claim(tx, decision, call, worker):
    body = decision.plan
    move, = [s for s in body['steps'] if s['step_id'] == call.step_id]
    notify = bool(decision.approval['change']['recipients'])
    if (not worker or move['depends_on'] != ['check', 'scope']
            or not notify and (move['side_effects'] != ['time_change']
                               or body['limits'] != ['no_attendee_notifications'])):
        raise PermissionError
    dependencies(tx, body)
    end = min(now() + timedelta(seconds=30), call.use_by)
    if not tx.connection.execute('''INSERT INTO prevention.calendar_claim
            (operation_key,operation_revision,attempt_id,lease_until) VALUES (%s,%s,%s,%s)
            ON CONFLICT (owner_id,operation_key) DO UPDATE SET operation_revision=excluded.operation_revision,
                attempt_id=excluded.attempt_id, lease_until=excluded.lease_until, consumed=false
            WHERE calendar_claim.lease_until<=%s AND calendar_claim.operation_revision<=excluded.operation_revision''',
            (call.operation_key, call.operation_revision, call.attempt_id, end, now())).rowcount:
        raise StaleAssignment
    leased = []
    for key in (*move['depends_on'], call.step_id):
        step, = [s for s in body['steps'] if s['step_id'] == key]
        old, handler, holder, wake = latest(tx, call.task_id, key)
        if (handler != step['action'] or old['state'] != 'waiting' or old['checkpoint'] != 'planned'
                or old['control_holder'] != tx.scope.agent_id or old['operation_key'] != step['operation_key']
                or holder or (key != call.step_id and (not wake or wake > now()))):
            raise StaleAssignment
        active = dict(old, state='running', checkpoint='checking_sources', wait_reason=None,
                      assignment_revision=old['assignment_revision'] + 1,
                      state_revision=old['state_revision'] + 1, next_check=end.isoformat())
        if key == call.step_id:
            active['attempt_id'] = call.attempt_id
        # Scope the lease to these three steps, never claim a different Task
        # merely because another wake for the same handler came first.
        tx._retire(old)
        tx._append(tx._step(plan.envelope(body, dict(active, handoff='H07'))), handler, worker)
        leased.append(active)
    return tuple(leased)


def require_lease(tx, ticket):
    call = ticket.call
    dependencies(tx, ticket.decision.plan)
    if not tx.connection.execute('''SELECT 1 FROM prevention.calendar_claim
        WHERE operation_key=%s AND operation_revision=%s AND attempt_id=%s AND lease_until>%s
        FOR UPDATE''', (call.operation_key, call.operation_revision, call.attempt_id, now())).fetchone():
        raise StaleAssignment


def finish(tx, ticket, problem):
    require_lease(tx, ticket)
    for expected in ticket.steps:
        step = expected['step_id']
        current, handler, worker, until = latest(tx, ticket.call.task_id, step)
        if (current != expected or worker != ticket.worker or not until or until <= now()
                or current['control_holder'] != tx.scope.agent_id):
            raise StaleAssignment
        if problem:
            state, checkpoint, reason = 'waiting', 'review', problem.reason
        elif step == ticket.call.step_id:
            state, checkpoint, reason = 'pending', 'attempt_recorded', 'verification'
        else:
            state, checkpoint, reason = 'succeeded', 'checked', None
        updated = dict(current, state=state, checkpoint=checkpoint, wait_reason=reason, next_check=None,
                       state_revision=current['state_revision'] + 1)
        tx.advance(plan.envelope(ticket.decision.plan, dict(updated, handoff='H07')), worker_id=worker)


def pending(tx, ticket):
    require_lease(tx, ticket)
    if not tx.connection.execute('''UPDATE prevention.calendar_claim SET consumed=true
        WHERE operation_key=%s AND attempt_id=%s AND NOT consumed''',
        (ticket.call.operation_key, ticket.call.attempt_id)).rowcount:
        raise StaleAssignment
    for claimed in ticket.steps:
        key = claimed['step_id']
        row, handler, worker, wake = latest(tx, ticket.call.task_id, key)
        if (worker or wake or row['control_holder'] != tx.scope.agent_id
                or row['operation_key'] != claimed['operation_key']
                or row['assignment_revision'] != claimed['assignment_revision']
                or row['state_revision'] != claimed['state_revision'] + 1
                or row['state'] != ('pending' if key == ticket.call.step_id else 'succeeded')
                or key == ticket.call.step_id and row.get('attempt_id') != ticket.call.attempt_id):
            raise StaleAssignment
