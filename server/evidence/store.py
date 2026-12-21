"""Apply authenticated H01 records and close evidence intervals atomically."""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
from uuid import uuid4

from psycopg.types.range import Range

from contracts import handoffs
from server.gates import Ref, require
from server.state import now
from .access import resolve


@dataclass(frozen=True)
class Notice:
    """A unique subject resolved by the trusted source adapter, not inferred from a title."""
    subject: str
    speaker: str
    quoted: bool = False
    category: str | None = None  # Only a trusted producer can establish the event type.


def identity(*parts):
    # Scope is enforced independently in PostgreSQL. Exclude the grant ID so
    # reauthorizing an old source cannot recover a forgotten field.
    return sha256(json.dumps(parts).encode()).digest()


def unpack(vault, sealed):
    return json.loads(vault.decrypt(bytes(sealed)))


def end(db, key, effective, instant, *, forgotten=False, before=0):
    db.execute('''INSERT INTO prevention.evidence_end (identity_key,effective,ended_at,forgotten,before_revision)
                  VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''', (key, effective, instant, forgotten, before))


def pieces(values):
    for name, value in values.items():
        if isinstance(value, dict) and name == 'headers':
            for child, data in value.items():
                yield f'headers.{child}', data
        elif name == 'body' and isinstance(value, dict):
            yield 'body.start', value['start']
        else:
            yield name, value


def corrects(record, notice):
    if notice is None or notice.quoted or notice.speaker == 'unknown':
        return None
    body = record['values'].get('body')
    if not isinstance(body, dict) or not body.get('corrects'):
        return None
    matches = [p for p in record['correction_evidence']
               if p['source_ref'] == body['corrects'] and p['source_ref'] != record['source_ref']
               and type(p['source_revision']) is int]
    return matches[0] if len(matches) == 1 else None


def apply(registry, credentials, record, *, grant_id, notice=None, valid_to=None):
    """Trusted producer boundary. No client endpoint can assert an observation or speaker."""
    handoffs.validate('H01', record)
    creds = tuple(credentials)
    route = dict(account_id=record['account_id'], agent_id=record['agent_id'], grant_id=grant_id)
    with registry.policies['authenticated'](creds, **route) as (tx, device):
        access = resolve(registry, tx, device, creds, grant_id)
        stamp = now()
        handoffs.receive('H01', record, session=device, authority=access.authority, now=stamp)
        if record['source_ref'] != access.source:
            raise PermissionError
        if (record['kind'] not in ('add', 'update') or not record['fields_read'] or record['gaps']
                or record['coverage'] not in ('complete', 'one', 'occurrence')):
            raise ValueError('incomplete observation')
        revision = record['source_revision']
        if type(revision) is not int or not 0 < revision < 10**20:
            raise ValueError('a provider-ordered revision is required')
        observed = datetime.fromisoformat(record['observed_at'])
        occurred = datetime.fromisoformat(record['occurred_at'])
        received = datetime.fromisoformat(record['received_at'])
        if not datetime.fromisoformat(access.terms['valid_from']) <= observed <= received <= stamp:
            raise PermissionError
        if valid_to is not None and (valid_to.tzinfo is None or valid_to <= occurred):
            raise ValueError('empty effective interval')
        effective = Range(occurred, valid_to, '[)')
        if access.operation == 'calendar':
            if notice is not None:
                raise PermissionError
            subject = access.source
        else:
            if not notice or not notice.subject.strip() or not notice.speaker.strip():
                raise ValueError('unresolved notice')
            subject = notice.subject
        require(tx, Ref('delete', subject))
        purpose = access.terms['purpose']
        db = tx.connection
        vault = registry.google.vault
        ids = []
        fields = list(pieces(record['values']))
        for field, value in fields:
            key = identity(access.source, revision, field)
            if db.execute('''SELECT 1 FROM prevention.evidence_end
                             WHERE identity_key = %s AND forgotten''', (key,)).fetchone():
                continue
            family = identity('revision', purpose, subject, access.source, field)
            speaker = notice.speaker if notice and not notice.quoted and field == 'body.start' else None
            claim = identity('claim', purpose, subject, access.source, revision, field, speaker)
            content = dict(value=value)
            if notice:
                content.update(speaker=notice.speaker if field.startswith('body') else 'unknown', quoted=notice.quoted)
                if field == 'body.start' and notice.category == 'interview':
                    content['category'] = 'interview'
            previous = corrects(record, notice) if field == 'body.start' else None
            corrected = None
            if previous:
                corrected = identity('claim', purpose, subject, previous['source_ref'],
                                     previous['source_revision'], field, speaker)
            old = db.execute('''SELECT evidence_id,subject,sealed,corrects_key FROM evidence_item
                                WHERE grant_id=%s AND revision=%s AND field=%s''',
                             (grant_id, revision, field)).fetchone()
            if old:
                if old[1] != subject or unpack(vault, old[2]) != content:
                    raise ValueError('conflicting source revision')
                if corrected and old[3] != corrected:
                    if old[3] is not None or db.execute(
                            'SELECT 1 FROM evidence_read WHERE purpose=%s AND read_id=%s',
                            (purpose, record['read_id'])).fetchone():
                        raise ValueError('conflicting correction')
                    # A fresh read can establish a relation missing from the first.
                    db.execute('UPDATE evidence_item SET corrects_key=%s WHERE evidence_id=%s',
                               (corrected, old[0]))
                    end(db, corrected, Range(None, None), stamp)
                ids.append(old[0])
                continue
            # Store boundaries without copying a speaker or a deleted value.
            # The same account lock as K04 serializes apply, forget and revoke.
            if db.execute('''SELECT 1 FROM prevention.evidence_end
                             WHERE identity_key=%s AND before_revision>%s''', (family, revision)).fetchone():
                raise ValueError('late revision')
            end(db, family, effective, stamp, before=revision)
            if corrected:
                # Even an earlier notice received out of order stays superseded.
                end(db, corrected, Range(None, None), stamp)
            item = uuid4()
            db.execute('''INSERT INTO evidence_item
                       (evidence_id,grant_id,source_ref,revision,subject,field,purpose,identity_key,
                        family_key,claim_key,corrects_key,effective,recorded_at,sealed)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                       (item, grant_id, access.source, revision, subject, field, purpose, key, family, claim,
                        corrected, effective, stamp, vault.encrypt(json.dumps(content).encode())))
            ids.append(item)
        if not ids:
            raise PermissionError
        args = (purpose, record['read_id'])
        inserted = db.execute('''INSERT INTO evidence_read
            (purpose,read_id,grant_id,observed_at,applied_at,item_ids,partial) VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING''', (*args, grant_id, observed, stamp, ids, len(ids) != len(fields))).rowcount
        if not inserted:
            existing = db.execute('''SELECT r.grant_id,r.observed_at,ARRAY(
                   SELECT i.evidence_id FROM evidence_item i WHERE i.evidence_id=ANY(r.item_ids)
                     AND NOT EXISTS (SELECT 1 FROM prevention.evidence_end e
                                     WHERE e.forgotten AND e.identity_key=i.identity_key))
                   FROM evidence_read r WHERE r.purpose=%s AND r.read_id=%s''', args).fetchone()
            if not existing or existing[:2] != (grant_id, observed) or set(existing[2]) != set(ids):
                raise ValueError('read ID already bound')
        # The account lock serializes withdrawal, but cannot freeze expiry.
        if now() >= access.until:
            raise PermissionError
        return {'outcome': 'received' if inserted else 'duplicate', 'response_id': record['read_id']}


def forget(registry, credentials, *, account_id, agent_id, grant_id, evidence_id):
    """Keep content-free boundaries. Never remove the older Claim's end marker."""
    creds = tuple(credentials)
    route = dict(account_id=account_id, agent_id=agent_id, grant_id=grant_id)
    with registry.policies['authenticated'](creds, **route) as (tx, device):
        resolve(registry, tx, device, creds, grant_id)
        db = tx.connection
        row = db.execute('''SELECT identity_key FROM evidence_item WHERE evidence_id=%s AND grant_id=%s''',
                         (evidence_id, grant_id)).fetchone()
        if not row:
            raise PermissionError
        end(db, row[0], Range(None, None), now(), forgotten=True)
        # Receipts hold only opaque item IDs. Other fields on the same
        # read remain independently usable through the join.
        db.execute('DELETE FROM evidence_item WHERE identity_key=%s', row)
