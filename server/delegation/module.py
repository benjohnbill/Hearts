"""Accept once inside C04's transaction. C06 and C07 own approval and dispatch."""
from datetime import datetime
from functools import partial
import json
from uuid import UUID, uuid4

from fastapi import APIRouter, Request

from server import gates
from server.access.module import credentials
from server.control import store
from server.responses.current import Stale
from server.responses.module import ProposalRoute
from server.state import now

from . import plan
from .context import active_plan


def snapshot(card):
    return {k: card[k] for k in ('opportunity_id', 'proposal_id', 'proposal_revision',
                                  'change', 'evidence', 'limits', 'missing_permissions')}


def accept(registry, tx, card, dependencies, outcome):
    """C04 has already authenticated the session and checked all grants, sources and response terms."""
    key = UUID(card['proposal_id'])
    revision = card['proposal_revision']
    db = tx.connection
    row = db.execute('''SELECT task_id,sealed,dependencies FROM delegated_task
        WHERE proposal_id=%s AND revision=%s FOR UPDATE''', (key, revision)).fetchone()
    if outcome == 'duplicate':
        # A receipt from an older release (or a lost binding on restore) does
        # not authorize a fresh Task. Never silently upgrade a previous click.
        if not row or not row[1] or row[2] != dependencies:
            raise Stale
        saved = json.loads(registry.google.vault.decrypt(bytes(row[1])))
        if saved['artifact'] != snapshot(card):
            raise Stale
        return row[0]
    if row or outcome != 'received' or card.get('questions'):
        raise Stale
    task = str(uuid4())
    body = plan.build(tx, card, task)
    artifact = dict(artifact=snapshot(card), plan=body)
    sealed = registry.google.vault.encrypt(json.dumps(artifact, allow_nan=False).encode())
    db.execute('''INSERT INTO delegated_task (task_id,proposal_id,revision,dependencies,delegated_at,sealed)
        VALUES (%s,%s,%s,%s,%s,%s)''', (task, key, revision, dependencies, now(), sealed))
    registry.policies['bind_task'](tx, task, dependencies)
    ready = plan.ready(plan.envelope(card, body), {s['step_id']: 'waiting' for s in body['steps']})
    for step in body['steps']:
        name = step['step_id']
        effect = step['action'] == 'calendar.change'
        if effect:
            gates.bind(tx, task, step['operation_key'])
        reason = 'needs_approval_and_write_access' if effect else 'dependencies'
        progress = dict(handoff='H07', task_id=task, step_id=name, operation_key=step['operation_key'],
                        state_revision=1, assignment_revision=1, state='waiting', checkpoint='planned',
                        control_holder=tx.scope.agent_id, wait_reason='ready' if name in ready else reason,
                        next_check=now().isoformat() if name in ready else None)
        tx.schedule(plan.envelope(card, progress), handler=step['action'])
        registry.policies['bind_progress'](tx, task, name, dependencies[0])
    return task


def read_plan(registry, creds, task, *, approval=None):
    with store.authorized(registry, creds, task) as (_, device, scopes, select):
        if len(scopes) != 1:
            raise PermissionError
        tx = select(*scopes[0])
        result, card, _ = active_plan(registry, tx, device, creds, task)
        if approval is not None:
            plan.check_approval(tx, result, card, approval)
        if datetime.fromisoformat(card['valid_until']) <= now():
            raise Stale
        return result


def accepted(registry, tx, device, creds, key, revision):
    """Recover only a previously bound Task, never create from a stale Proposal."""
    row = tx.connection.execute('''SELECT task_id FROM delegated_task WHERE proposal_id=%s
                                   AND revision=%s''', (UUID(key), revision)).fetchone()
    if not row:
        raise Stale
    _, card, dependencies = active_plan(registry, tx, device, creds, row[0])
    return card, dependencies


def register(registry):
    registry.delegations['accepted'] = partial(accepted, registry)
    registry.delegations['accept'] = partial(accept, registry)
    registry.policies['delegated_plan'] = partial(read_plan, registry)
    router = APIRouter(route_class=ProposalRoute)

    @router.get('/v1/tasks/{task_id}/plan')
    def task_plan(task_id: str, request: Request):
        return read_plan(registry, credentials(request), task_id)

    registry.routers.append(router)
