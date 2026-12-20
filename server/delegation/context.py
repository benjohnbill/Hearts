"""Revalidate accepted work independently of the closed Proposal's delivery state."""
from datetime import datetime
import json

from server.access import grants
from server.calendar.decision.snapshot import Snapshot
from server.calendar.evidence.compare import compare
from server.calendar.evidence.module import Refresh
from server.evidence.access import resolve
from server.google.read.module import PERIOD
from server.responses.current import Stale
from server.state import now

from . import plan


def load(registry, tx, device, task):
    row = tx.connection.execute('''SELECT sealed,dependencies,proposal_id::text,revision
        FROM delegated_task WHERE task_id=%s''', (task,)).fetchone()
    if not row or not row[0]:
        raise PermissionError
    sealed, dependencies, key, revision = row
    for generation in dependencies:
        grants.current(tx, generation, device=device)
    saved = json.loads(registry.google.vault.decrypt(bytes(sealed)))
    card = saved['artifact']
    if (card['proposal_id'], card['proposal_revision'], saved['plan']['task_id']) != (key, revision, task):
        raise Stale
    return saved, dependencies


def active_plan(registry, tx, device, creds, task):
    saved, dependencies = load(registry, tx, device, task)
    card = saved['artifact']
    scope = tx.scope
    # A new delivery invalidates the earlier read IDs, not the delegation.
    # Require every replacement receipt under the original grants and sources.
    row = tx.connection.execute("""SELECT generation,refresh_id,binding,delivery,reads,requested_at
        FROM calendar_refresh WHERE opportunity_id=%s AND status IN ('waiting','mismatch','duplicate')
        FOR UPDATE""", (card['opportunity_id'],)).fetchone()
    if not row:
        raise Stale
    generation, refresh_id, binding, delivery, reads, stamp = row
    request = Refresh(scope.account_id, scope.agent_id, card['opportunity_id'], generation,
                      refresh_id, dependencies[0], tuple(dependencies[2::2]))
    deadline = stamp + PERIOD
    if (request.binding != binding or len(reads) != len(card['evidence'])
            or len(reads) != len(request.grants) or deadline <= now()):
        raise Stale
    records = []
    for grant, parent, read, source in zip(request.grants, dependencies[1::2], reads, card['evidence'], strict=True):
        access = resolve(registry, tx, device, creds, grant)
        if parent != access.authority['parent_id'] or access.source != source['source_ref']:
            raise PermissionError
        if grant == request.calendar:
            target = access
        checkpoint = tx.connection.execute('''SELECT sealed,next_check FROM google_read_state
            WHERE collection_id=%s AND processing_id=%s AND NOT deleted
              AND gap IS NULL AND history_gap IS NULL AND next_check>%s''', (parent, grant, now())).fetchone()
        if not checkpoint or not checkpoint[0]:
            raise Stale
        record = json.loads(registry.google.vault.decrypt(bytes(checkpoint[0])))
        if (record['delivery_id'] != delivery or record['read_id'] != read or record['gaps']
                or any(record[k] != v for k, v in source.items()) or record['grant'] != access.terms
                or not stamp <= datetime.fromisoformat(record['observed_at']) <= now()):
            raise Stale
        deadline = min(deadline, checkpoint[1], access.until)
        records.append(record)
    answer = Snapshot(registry)._query(tx, device, creds, request, target, records)
    result = compare(answer, records, deadline)
    if (result.status != 'mismatch' or answer.observed_states[0]['values'] != records[0]['values']
            or result.valid_until <= now()):
        raise Stale
    card.update(contract_version='1.2.0', required_extensions=[], requester_id=scope.requester_id,
                owner_id=scope.owner_id, agent_id=scope.agent_id, roles=['owner'], device_session=device,
                grant=target.terms, valid_until=result.valid_until.isoformat())
    body = plan.envelope(card, saved['plan'])
    plan.current_effect(tx, body, card)
    return body, card, dependencies
