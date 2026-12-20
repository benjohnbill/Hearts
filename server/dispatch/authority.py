"""Rebuild the approved change from the database at every admission point."""
from contextlib import contextmanager
from dataclasses import dataclass
import json

from server import gates
from server.access import sessions
from server.approval import store
from server.approval.terms import rights
from server.control.store import authorized
from server.delegation import plan
from server.evidence.access import resolve
from server.google.change import wire
from server.google.read.wire import CALENDAR
from server.responses.current import Stale
from server.state import now

from . import notices


@dataclass(frozen=True)
class Snapshot:
    transport: object
    endpoint: tuple
    bindings: tuple
    pairs: tuple
    read_ids: tuple
    notices: dict
    refs: tuple


@contextmanager
def locked(registry, creds, task):
    with authorized(registry, creds, task) as (_, device, scopes, select):
        if len(scopes) != 1:
            raise PermissionError
        yield select(*scopes[0]), device


def current(registry, tx, device, creds, task, identity):
    if not identity:
        raise PermissionError
    ctx = store.context(registry, tx, device, creds, task, 'move')
    if ctx[1]['change']['recipients']:
        return notices.approved(tx, registry, ctx, identity)
    return store.resolve(tx, ctx, expected=identity)


def snapshot(registry, tx, device, creds, decision, additional):
    endpoint = wire.destination(registry)
    reader = registry.policies['google_read']
    approval, dependencies = decision.approval, decision.dependencies
    refs = [gates.Ref('session', key) for key in {device, approval['device_session']}]
    refs.append(gates.Ref('revoke', decision.write_grant_id))
    for generation in approval['change'].get('notification_grants', {}).values():
        refs.append(gates.Ref('revoke', generation))
    pairs = list(zip(dependencies[1::2], dependencies[::2], strict=True))
    for generation in additional:
        access = resolve(registry, tx, device, creds, generation)
        if (access.operation != 'body' or access.terms['purpose'] != 'compare'
                or access.terms['allowed_fields'] != ['body']):
            raise PermissionError
        pairs.append((access.authority['parent_id'], generation))
    bindings, reads, notices = [], [], {}
    for i, (parent, processing) in enumerate(pairs):
        binding = reader.bindings.get(parent)
        if (not binding or binding.owner != tx.scope.owner_id or binding.account != tx.scope.account_id
                or binding.agent != tx.scope.agent_id or binding.purpose != 'compare'
                or binding.operation != ('body' if i else 'calendar')
                or binding.fields != (('body',) if i else CALENDAR)
                or i and binding.remote != bindings[0].remote):
            raise PermissionError
        bindings.append(binding)
        refs.extend([gates.Ref('revoke', parent), gates.Ref('revoke', processing),
                     gates.Ref('delete', binding.source)])
        if i >= len(approval['evidence']):
            continue
        source = approval['evidence'][i]
        if binding.source != source['source_ref']:
            raise Stale
        row = tx.connection.execute('''SELECT sealed FROM google_read_state
            WHERE collection_id=%s AND processing_id=%s AND NOT deleted
              AND gap IS NULL AND history_gap IS NULL AND next_check>%s''',
            (parent, processing, now())).fetchone()
        if not row or not row[0]:
            raise Stale
        observation = json.loads(registry.google.vault.decrypt(bytes(row[0])))
        reads.append((observation['delivery_id'], observation['read_id']))
        if i:
            notices[binding.source] = (source['source_revision'], observation['values']['body'])
    if not notices or len(reads) != len(approval['evidence']):
        raise Stale
    return Snapshot(reader.transport, endpoint, tuple(bindings), tuple(pairs), tuple(reads),
                    notices, tuple(sorted(set(refs))))


def consumed(registry, tx, device, creds, ticket):
    """K10 has consumed the approval. Authenticate the exact committed
    attempt without reopening it for this or any other worker.
    """
    call = ticket.call
    body, card, move, dependencies = store.context(registry, tx, device, creds, call.task_id, call.step_id)
    saved = ticket.decision
    value = saved.approval
    if (store.head(tx, move) != call.approval_id or body != saved.plan
            or tuple(dependencies) != saved.dependencies or value['change'] != card['change']):
        raise Stale
    if card['change']['recipients']:
        if notices.approved(tx, registry, (body, card, move, dependencies), call.approval_id,
                            consumed=True) != saved:
            raise Stale
    elif rights(tx, card, saved.write_grant_id) != value['grant']:
        raise Stale
    row = tx.connection.execute("""SELECT r.attempt_id FROM prevention.record r
        JOIN operation_gate g ON r.binding_id=g.binding_id AND r.subject=g.operation_key
        JOIN prevention.cost_entry c ON c.attempt_id=r.attempt_id AND c.dispatched AND c.spent IS NULL
        WHERE r.kind='send' AND g.task_id=%s AND r.subject=%s AND r.step_id=%s
          AND NOT EXISTS (SELECT 1 FROM prevention.terminal t
                          WHERE t.operation_key=r.subject AND t.attempt_id=r.attempt_id)
          AND r.approval_id=%s AND r.attempt_id=%s""",
        (call.task_id, call.operation_key, call.step_id, call.approval_id, call.attempt_id)).fetchone()
    if not row:
        raise Stale
    if snapshot(registry, tx, device, creds, saved, ticket.additional) != ticket.sources:
        raise Stale
    report = registry.cost.allowance(tx, *ticket.sources.refs)
    if report['funding'] != 'simulated':
        raise PermissionError
    sessions.recheck(tx, device, creds)
    plan.check_approval(tx, body, card, value)
