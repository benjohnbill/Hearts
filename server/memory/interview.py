"""D13 consent and matching under the caller's K04 account lock and scoped RLS."""
from datetime import timedelta
from secrets import token_urlsafe
from uuid import uuid4

from server.evidence.store import identity, unpack
from server.responses.current import Stale
from server.state import now
from . import store


NAME = 'meeting.interview'
SLOT = identity('memory.slot', 'compare', 'self', NAME, 'preference')
QUESTION = '앞으로 이 계정의 면접 시간 변경만 회의 중에도 바로 알려드릴까요?'


def enabled(db, vault):
    # Only a confirmed owner preference survives an ordinary OAuth token refresh.
    # Never reuse its old grant to read the event or the mail.
    rows = db.execute("""
        SELECT f.sealed FROM memory_field f JOIN access_grant g USING (grant_id)
        JOIN access_grant p ON p.grant_id=g.parent_id
        WHERE f.kind='preference' AND f.slot=%s AND f.basis='confirmed'
          AND f.scope_kind='base' AND f.purpose='compare' AND f.effective @> %s
          AND memory_grant_active(f.grant_id) AND p.withdrawn_at IS NULL
          AND memory_has_proof(f.memory_id)
          AND NOT EXISTS (SELECT 1 FROM prevention.memory_end e WHERE e.block_key=f.version_key)
          AND NOT EXISTS (SELECT 1 FROM prevention.record r
               WHERE r.owner_id=g.owner_id AND r.account_id=g.account_id AND
                ((r.kind='delete' AND r.subject IN (g.source_ref,p.source_ref))
                 OR (r.kind='unshare' AND r.subject IN (g.grant_id,p.grant_id))))
        LIMIT 2""", (SLOT, now())).fetchall()
    return len(rows) == 1 and unpack(vault, rows[0][0])['value'] == 'on'


def cancel(db):
    db.execute('DELETE FROM prevention.interview_prompt')


def challenge(db, binding, valid_until):
    cancel(db)
    token = token_urlsafe(32)
    expires = min(valid_until, now() + timedelta(minutes=5))
    db.execute('INSERT INTO prevention.interview_prompt (binding,expires_at) VALUES (%s,%s)',
               (identity(NAME, binding, token), expires))
    return dict(confirmation_token=token, expires_at=expires.isoformat())


def confirm(db, vault, grant, binding, token, accept):
    consumed = db.execute("""DELETE FROM prevention.interview_prompt
                            WHERE binding=%s AND expires_at>%s RETURNING 1""",
                          (identity(NAME, binding, token), now())).fetchone()
    if not consumed:
        raise Stale
    if not accept or enabled(db, vault):
        return False
    # The proof identifies this explicit choice. Never store the raw token or user text.
    event = 'interview-consent-' + str(uuid4())
    field = store.Field('self', NAME, 'on', event, 'preference', 'confirmed')
    store.write(db, vault, grant, field, [[event]], replace=True)
    return True


def disable(db):
    cancel(db)
    rows = db.execute("""SELECT memory_id,grant_id FROM memory_field
                        WHERE slot=%s AND kind='preference'""", (SLOT,)).fetchall()
    for mid, grant in rows:
        store.forget(db, grant, str(mid), [])
    return bool(rows)


def matches(tx, vault, result, records):
    """Only call with the live C02 comparison and its matching K07 records."""
    if (result.status != 'mismatch' or result.reason != 'different_start'
            or not result.valid_until or result.valid_until <= now() or len(records) < 2
            or not result.evidence_ids or not result.current_start or not result.announced_start
            or result.current_start == result.announced_start):
        return False
    if any((r['owner_id'], r['account_id'], r['agent_id']) !=
           (tx.scope.owner_id, tx.scope.account_id, tx.scope.agent_id) for r in records):
        return False
    event, *mail = records
    # No inference from a subject line, an agent name or the client's message.
    inputs = tx.connection.execute("""
        SELECT source_ref,revision,sealed FROM evidence_item
        WHERE evidence_id=ANY(%s::uuid[]) AND subject=%s AND field='body.start'
          AND purpose='compare' AND memory_grant_active(grant_id)
          AND NOT EXISTS (SELECT 1 FROM prevention.evidence_end e
                          WHERE e.identity_key=evidence_item.identity_key AND e.forgotten)
        """, (list(result.evidence_ids), event['source_ref'])).fetchall()
    if {(source, int(rev)) for source, rev, _ in inputs} != {
            (r['source_ref'], r['source_revision']) for r in mail}:
        return False
    for _, _, sealed in inputs:
        notice = unpack(vault, sealed)
        if (notice.get('category') != 'interview' or notice.get('speaker') != 'organizer'
                or notice.get('quoted') is not False):
            return False
    return enabled(tx.connection, vault)
