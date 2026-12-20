"""K03 routes from an owner-visible index, then authorizes inside the actual read."""
from server.access import grants, sessions
from server.gates import Ref, require
from server.state import Scope


def bind_progress(tx, task_id, step_id, grant_id):
    grants.current(tx, grant_id)
    if not tx.connection.execute('''
        SELECT 1 FROM step_state WHERE task_id = %s AND step_id = %s
    ''', (task_id, step_id)).fetchone():
        raise PermissionError
    tx.connection.execute('''
        INSERT INTO access_step (task_id,step_id,grant_id) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING
    ''', (task_id, step_id, grant_id))
    if _binding(tx, task_id, step_id) != (tx.scope, grant_id):
        raise PermissionError


def _binding(tx, task_id, step_id):
    row = tx.connection.execute('''
        SELECT account_id, agent_id, grant_id FROM access_step WHERE task_id = %s AND step_id = %s
    ''', (task_id, step_id)).fetchone()
    if not row:
        raise PermissionError
    return tx.scope._replace(account_id=row[0] or None, agent_id=row[1]), row[2]


def _envelope(tx, device, task_id, step_id):
    require(tx, Ref('session', device))
    sessions.active(tx, device)
    scope, generation = _binding(tx, task_id, step_id)
    if scope != tx.scope or scope.owner_id != scope.requester_id:
        raise PermissionError
    grant = grants.current(tx, generation, device=device)
    return dict(contract_version='1.2.0', required_extensions=[], requester_id=scope.requester_id,
                owner_id=scope.owner_id, roles=['owner'], agent_id=scope.agent_id,
                device_session=device, grant=grant['grant'])


def progress(database, device, task_id, step_id):
    # Only a routing hint; both passes verify current membership and origin.
    owner = device.partition('.')[0]
    with database.transaction(Scope(owner, owner, None, 'primary')) as tx:
        require(tx, Ref('session', device))
        sessions.active(tx, device)
        scope, _ = _binding(tx, task_id, step_id)
    with database.transaction(scope) as tx:
        return scope, _envelope(tx, device, task_id, step_id)


def progress_at_use(tx, device, task_id, step_id, envelope, *, credentials):
    sessions.recheck(tx, device, credentials)
    if envelope != _envelope(tx, device, task_id, step_id):
        raise PermissionError
    return True
