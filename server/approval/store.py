"""Issue and resolve Action approval inside the caller's K04/K10 transaction."""
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from server.delegation import plan
from server.delegation.context import active_plan
from server.delegation.intent import digest
from server.responses.current import Missing, Stale
from server.state import now

from .terms import limit, terms, vault


class Authorized(NamedTuple):
    plan: dict
    approval: dict
    write_grant_id: str
    dependencies: tuple[str, ...]


def head(tx, move):
    row = tx.connection.execute('''SELECT approval_id::text FROM prevention.approval_head
        WHERE operation_key=%s''', (move['operation_key'],)).fetchone()
    return row[0] if row else None


def eligible(tx, move, stamp):
    # K05 misses need a new decision. A lost send must first be reconciled
    # by K10. Neither a retry nor another Task can revive it.
    if tx.connection.execute("""
        SELECT 1 FROM prevention.missed_change WHERE operation_key=%s AND missed_at >= %s
        UNION ALL
        SELECT 1 FROM prevention.record r LEFT JOIN prevention.terminal t
          ON (t.owner_id,t.operation_key,t.attempt_id)=(r.owner_id,r.subject,r.attempt_id)
        WHERE r.kind='send' AND r.subject=%s AND (t.recorded_at IS NULL OR t.recorded_at >= %s)
        """, (move['operation_key'], stamp, move['operation_key'], stamp)).fetchone():
        raise Stale


def record(tx, body, card, move, identity, generation, stamp, expiry, device):
    value = terms(tx, card, generation, body, move)
    value.update(handoff='H06', approval_id=identity, approver_id=card['owner_id'],
                 device_session=device, approved_at=stamp.astimezone(UTC).isoformat(),
                 expires_at=expiry.astimezone(UTC).isoformat())
    eligible(tx, move, stamp)
    plan.check_approval(tx, body, card, value)
    return value


def context(registry, tx, device, creds, task, step):
    vault(registry)
    body, card, dependencies = active_plan(registry, tx, device, creds, task)
    move = plan.current_effect(tx, body, card)
    if move['step_id'] != step:
        raise Missing
    return body, card, move, dependencies


def resolve(tx, ctx, *, expected=None):
    body, card, move, dependencies = ctx
    identity = head(tx, move)
    if not identity:
        raise Missing
    if expected is not None and identity != expected:
        raise Stale
    row = tx.connection.execute('''SELECT device_id,write_grant_id,approved_at,expires_at,record_digest
        FROM action_approval WHERE approval_id=%s AND task_id=%s AND step_id=%s''',
        (identity, body['task_id'], move['step_id'])).fetchone()
    if not row:
        raise Stale
    device, generation, stamp, expiry, signature = row
    value = record(tx, body, card, move, identity, generation, stamp, expiry, device)
    if digest(value) != signature:
        raise Stale
    return Authorized(body, value, generation, tuple(dependencies))


def current(registry, tx, device, creds, task, step, *, approval_id):
    """For C07. Re-resolve the persisted decision under the dispatch lock.
    The HTTP response, even a valid H06, is never a dispatch credential.
    """
    if not approval_id:
        raise Missing
    return resolve(tx, context(registry, tx, device, creds, task, step), expected=approval_id)


def issue(tx, ctx, decision, stamp):
    body, card, move, _ = ctx
    shown = decision.displayed
    generation, identity = shown['write_grant_id'], shown['response_id']
    direct = decision.decision == 'direct'
    expected = terms(tx, card, generation, None if direct else body, move)
    if any(shown[k] != v for k, v in expected.items()):
        raise Stale
    signature = digest(shown, decision.responded_at)
    old = tx.connection.execute('SELECT request_digest FROM action_approval WHERE approval_id=%s',
                                (identity,)).fetchone()
    if old:
        if old[0] != signature:
            raise Stale
        return resolve(tx, ctx, expected=identity).approval
    if head(tx, move) != shown['prior']:
        raise Stale
    expiry = min(stamp + timedelta(minutes=10), limit(tx, card, expected['grant']),
                 datetime.fromisoformat(shown['valid_until']))
    value = record(tx, body, card, move, identity, generation, stamp, expiry, card['device_session'])
    tx.connection.execute('''INSERT INTO action_approval
        (approval_id,task_id,step_id,device_id,write_grant_id,approved_at,expires_at,
         decision,request_digest,record_digest) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
        (identity, body['task_id'], move['step_id'], card['device_session'], generation, stamp,
         expiry, decision.decision, signature, digest(value)))
    if not tx.connection.execute('''INSERT INTO prevention.approval_head (operation_key,approval_id)
        VALUES (%s,%s) ON CONFLICT (owner_id,operation_key) DO UPDATE SET approval_id=excluded.approval_id
        WHERE approval_head.approval_id=%s''', (move['operation_key'], identity, shown['prior'])).rowcount:
        raise Stale
    if expiry <= now():
        raise Stale
    return value
