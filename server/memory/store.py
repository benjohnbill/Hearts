"""Private, encrypted fields. All operations run under the K04 account lock."""
from dataclasses import dataclass
from datetime import datetime
import json
from uuid import UUID, uuid4

from psycopg.types.range import Range

from server.evidence.store import identity, unpack
from server.state import now


@dataclass(frozen=True)
class Field:
    subject: str
    name: str
    value: str
    event: str                       # immutable, scoped owner message / derivation ID
    kind: str = 'fact'
    basis: str = 'explicit'
    scope: str = 'base'
    until: datetime | None = None


@dataclass(frozen=True)
class Hit:
    memory_id: str
    subject: str
    name: str
    value: str
    kind: str
    basis: str
    scope: str
    start: datetime
    end: datetime | None
    recorded: datetime
    sources: tuple
    speaker: str | None = None
    revision: int | None = None


def message(ref):
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError('missing source')
    return identity('memory.message', ref)


def mark(db, key, reason):
    return db.execute("""INSERT INTO prevention.memory_end (block_key,reason,ended_at)
        VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""", (key, reason, now())).rowcount


def boundaries(db):
    return {key for key, in db.execute('SELECT block_key FROM prevention.memory_end')}


def input_key(db, ref, allowed, purpose, derived):
    if derived and isinstance(ref, str):
        try:
            ref = UUID(ref)
        except ValueError:
            pass
    if isinstance(ref, UUID):
        if str(ref) not in allowed:
            raise PermissionError
        row = db.execute("""SELECT identity_key FROM evidence_item
            WHERE evidence_id=%s AND purpose=%s""", (ref, purpose)).fetchone()
        if not row:
            raise PermissionError
        return identity('memory.k07', bytes(row[0]).hex()), 'k07', ref
    return message(ref), 'message', None


def write(db, vault, grant, field, proofs, *, task=None, allowed=(), replace=False):
    stamp = now()
    purpose = grant['grant']['purpose']
    if not all(isinstance(x, str) and x.strip() for x in
               (field.subject, field.name, field.value, field.event)):
        raise ValueError('missing field')
    if (not proofs or any(not group for group in proofs)
            or (field.scope == 'task') != bool(task)
            or (field.scope == 'period') != (field.until is not None)
            or (field.until and (field.until.tzinfo is None or field.until <= stamp))):
        raise ValueError('invalid scope or inputs')
    slot = identity('memory.slot', purpose, field.subject, field.name, field.kind)
    version = identity('memory.version', slot.hex(), field.event)
    groups = [[input_key(db, ref, allowed, purpose, field.kind == 'derived')
               for ref in group] for group in proofs]
    if any(len({item[0] for item in group}) != len(group) for group in groups):
        raise ValueError('duplicate evidence')
    blocked = boundaries(db)
    if version in blocked or any(k in blocked or extraction(slot, k) in blocked
                                 for group in groups for k, _, _ in group):
        raise PermissionError
    # Keep input references in the encrypted envelope. The SQL links carry opaque keys only.
    content = dict(subject=field.subject, name=field.name, value=field.value,
                   sources=[[str(ref) for ref in group] for group in proofs],
                   shape=[[k.hex() for k, _, _ in group] for group in groups])
    prior = db.execute("""SELECT memory_id,grant_id,basis,scope_kind,task_id,upper(effective),sealed
                          FROM memory_field WHERE version_key=%s""", (version,)).fetchone()
    if prior:
        if (prior[1:6] != (grant['grant_id'], field.basis, field.scope, task, field.until)
                or unpack(vault, prior[6]) != content):
            raise ValueError('conflicting event')
        return str(prior[0])
    if replace:
        for old, in db.execute("""SELECT version_key FROM memory_field
            WHERE slot=%s AND scope_kind=%s AND task_id IS NOT DISTINCT FROM %s
              AND (kind='preference' OR grant_id=%s) AND effective @> %s""",
                               (slot, field.scope, task, grant['grant_id'], stamp)):
            if old not in blocked:
                mark(db, old, 'superseded')
    mid = uuid4()
    sealed = vault.encrypt(json.dumps(content).encode())
    db.execute("""INSERT INTO memory_field
        (memory_id,grant_id,purpose,kind,basis,slot,version_key,scope_kind,task_id,effective,recorded_at,sealed)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (mid, grant['grant_id'], purpose, field.kind, field.basis, slot, version,
         field.scope, task, Range(stamp, field.until, '[)'), stamp, sealed))
    for number, group in enumerate(groups, 1):
        for k, kind, item in group:
            db.execute("""INSERT INTO memory_dependency
                (memory_id,proof_no,source_key,source_kind,evidence_id) VALUES (%s,%s,%s,%s,%s)""",
                (mid, number, k, kind, item))
    return str(mid)


def extraction(slot, source):
    return identity('memory.extraction', slot.hex(), source.hex())


def eligible(db, vault, grant, valid, known, task, allowed, preferences):
    if known > now():
        raise ValueError('future knowledge')
    rows = db.execute("""
        SELECT f.memory_id,f.kind,f.basis,f.scope_kind,lower(f.effective),upper(f.effective),
               f.recorded_at,f.sealed,f.slot,d.proof_no,d.source_key,d.source_kind,d.evidence_id
        FROM memory_field f JOIN memory_dependency d USING (memory_id)
        WHERE (f.grant_id=%s OR (f.kind='preference' AND f.memory_id=ANY(%s::uuid[])))
          AND f.purpose=%s AND f.effective @> %s AND f.recorded_at<=%s
          AND (f.scope_kind <> 'task' OR f.task_id=%s)
          AND NOT EXISTS (SELECT 1 FROM prevention.memory_end e WHERE e.block_key=f.version_key
                           AND (e.reason <> 'superseded' OR e.ended_at<=%s))
        ORDER BY f.recorded_at DESC,f.memory_id,d.proof_no
        """, (grant['grant_id'], preferences, grant['grant']['purpose'], valid, known, task, known))
    blocked = boundaries(db)
    matches = {}
    for mid, kind, basis, scope, start, end, recorded, sealed, slot, n, k, origin, item in rows:
        meta, groups = matches.setdefault(mid, ((kind, basis, scope, start, end, recorded, sealed), {}))
        permitted = (k not in blocked and extraction(slot, k) not in blocked
                     and (origin == 'message' or (item is not None and str(item) in allowed)))
        groups.setdefault(n, {})[k.hex()] = permitted
    for mid, (meta, groups) in matches.items():
        complete = [n for n, inputs in groups.items() if all(inputs.values())]
        if not complete:
            continue
        content = unpack(vault, meta[-1])
        sources = tuple(tuple(content['sources'][n-1]) for n in complete
                        if set(content['shape'][n-1]) == groups[n].keys())
        if sources:
            yield Hit(str(mid), content['subject'], content['name'], content['value'], *meta[:-1], sources)


def forget(db, grant_id, mid, preferences):
    row = db.execute("""SELECT version_key,slot FROM memory_field WHERE memory_id=%s
                       AND (grant_id=%s OR (kind='preference' AND memory_id=ANY(%s::uuid[])))""",
                     (UUID(mid), grant_id, preferences)).fetchone()
    if not row:
        return False
    version, slot = row
    mark(db, version, 'forgotten')
    if slot == identity('memory.slot', 'compare', 'self', 'meeting.interview', 'preference'):
        db.execute('DELETE FROM prevention.interview_prompt')
    else:
        db.execute('DELETE FROM prevention.memory_prompt')
    for source, in db.execute('SELECT source_key FROM memory_dependency WHERE memory_id=%s', (mid,)):
        mark(db, extraction(slot, source), 'forgotten')
    db.execute('DELETE FROM memory_field WHERE memory_id=%s', (mid,))
    return True


def reconcile(db):
    """Run inside the K10 restore transaction before reopening the service, or after source removal."""
    return db.execute("""
        DELETE FROM memory_field f WHERE EXISTS (
            SELECT 1 FROM prevention.memory_end e WHERE e.owner_id=f.owner_id
            AND e.account_id=f.account_id AND e.agent_id=f.agent_id
            AND e.block_key=f.version_key AND e.reason='forgotten'
        ) OR NOT memory_grant_active(f.grant_id) OR NOT memory_has_proof(f.memory_id)""").rowcount
