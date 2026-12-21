"""Consume an already approved occurrence. Never upgrade a C06 private
instruction or interpret an attendee's inclusion as acceptance.
"""
from datetime import UTC

from server.access import grants
from server.access.directory import require_recipient
from server.approval import store
from server.delegation import plan
from server.delegation.intent import digest
from server.responses.current import Stale


def approved(tx, registry, ctx, identity, *, consumed=False):
    body, card, move, dependencies = ctx
    change = card['change']
    recipients = change['recipients']
    occurrence = change.get('occurrence')
    shares = change.get('notification_grants', {})
    if (not recipients or len(set(recipients)) != len(recipients)
            or set(shares) != set(recipients) or not isinstance(occurrence, dict)
            or not all(isinstance(occurrence.get(k), str) and occurrence[k].strip()
                       for k in ('series_id', 'original_start'))
            or change['effects'] != ['일정 시간 변경', '참석자 통지']
            or move['side_effects'] != ['time_change', 'notify_attendees']
            or body['limits'] != ['one_occurrence', 'notify_exact_attendees']
            or store.head(tx, move) != identity):
        raise Stale
    # This path requires a persisted, explicit decision from the upstream
    # issuer. The private-only direct instruction cannot satisfy it.
    row = tx.connection.execute("""SELECT device_id,write_grant_id,approved_at,expires_at,record_digest
        FROM action_approval WHERE approval_id=%s AND task_id=%s AND step_id=%s AND decision='approve'""",
        (identity, body['task_id'], move['step_id'])).fetchone()
    if not row:
        raise PermissionError
    device, generation, stamp, expiry, signature = row
    write = grants.current(tx, generation, device=device)
    grant = write['grant']
    fields = grants.FIELDS['write']
    if (write['provider_scope'] != grants.SCOPES['write'] or write['operation'] != 'write'
            or write['source_ref'] != change['target'] or write['data_type'] != 'calendar'
            or grant['purpose'] != card['grant']['purpose'] or grant['audience'] != tx.scope.agent_id
            or grant['destination'] != 'google' or grant['channel'] != 'oauth'
            or set(grant['allowed_fields']) != set(fields)):
        raise PermissionError
    for recipient in recipients:
        entry = grants.current(tx, shares[recipient], device=device)
        terms = entry['grant']
        if (entry['operation'] != 'share' or entry['parent_id'] != dependencies[1]
                or entry['source_ref'] != change['target'] or entry['data_type'] != 'calendar'
                or terms['audience'] != recipient or terms['channel'] != 'calendar'
                or terms['purpose'] != grant['purpose'] or set(terms['allowed_fields']) != set(fields)):
            raise PermissionError
        require_recipient(registry, tx, recipient, 'calendar', terms['destination'])
    value = plan.envelope(card, {k: card[k] for k in ('proposal_id', 'proposal_revision', 'change', 'evidence')})
    value.update({k: move[k] for k in ('step_id', 'operation_key', 'operation_revision', 'intent')})
    value.update(handoff='H06', task_id=body['task_id'], approval_id=identity, scope='displayed_change',
                 approver_id=tx.scope.owner_id, device_session=device, approved_at=stamp.astimezone(UTC).isoformat(),
                 expires_at=expiry.astimezone(UTC).isoformat(), grant=dict(grant, audience=tx.scope.owner_id,
                 channel='app', destination='control', purpose='change', allowed_fields=fields))
    if digest(value) != signature:
        raise Stale
    if not consumed:
        store.eligible(tx, move, stamp)
    plan.check_approval(tx, body, card, value)
    return store.Authorized(body, value, generation, tuple(dependencies))
