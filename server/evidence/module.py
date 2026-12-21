"""K07 synchronous handoffs. Keep grants separate even in a combined answer."""
from dataclasses import dataclass
from datetime import datetime
from functools import partial

from contracts import handoffs
from server.gates import require_active
from server.state import now
from . import store
from .access import resolve


@dataclass(frozen=True)
class Evidence:
    """An atomic set of H02 replies, one per original processing grant."""
    replies: tuple[dict, ...]

    @property
    def applied_read_ids(self):
        applied = {key for part in self.replies for key in part['applied_read_ids']}
        return [key for key in self.replies[0]['required_read_ids'] if key in applied]

    @property
    def claims(self):
        return [c for part in self.replies for c in part['claims']]

    @property
    def observed_states(self):
        return [s for part in self.replies for s in part['observed_states']]

    @property
    def complete(self):
        first = self.replies[0]
        return (bool(first['required_read_ids']) and self.applied_read_ids == first['required_read_ids']
                and not first['unknowns'] and not first['conflicts'])


def register(registry):
    registry.policies.update(apply_observation=partial(store.apply, registry),
                             evidence=partial(query, registry),
                             evidence_at_use=partial(at_use, registry),
                             forget_evidence=partial(store.forget, registry))


def _deadline(registry, tx, device, request, grants):
    until = min(access.until for access in grants.values())
    if 'task_id' in request:
        # Only the Task owner can verify a live delegation for this exact
        # scope, purpose and target. A task ID or a scheduled step is insufficient.
        verify = registry.delegations.get('evidence')
        if not verify:
            raise PermissionError
        task = request['task_id']
        require_active(tx, task, f'evidence:{task}')
        delegated_until = verify(tx, device, task, request['target'], request['grant']['purpose'])
        if (not isinstance(delegated_until, datetime) or delegated_until.tzinfo is None
                or delegated_until <= now()):
            raise PermissionError
        until = min(until, delegated_until)
    return until


def _part(request, access):
    # Never copy arbitrary optional input fields to the evidence channel.
    target = {k: request['target'][k] for k in ('owner_id','account_id','source_ref','source_revision')}
    identity = {k: request[k] for k in ('owner_id','requester_id','agent_id','device_session',
                                        'opportunity_id','task_id','valid_at','known_at') if k in request}
    return dict(identity, roles=['owner'], contract_version='1.2.0', required_extensions=['source_fields.v1'],
                target=target, handoff='H02', direction='reply', grant=access.terms,
                required_read_ids=list(request['required_read_ids']), applied_read_ids=[],
                claims=[], observed_states=[], evidence_ids=[])


def query(registry, credentials, request, *, grant_id, sources=()):
    """Use an explicit allowlist of processing generations. Never search sibling agents."""
    handoffs.validate('H02', request)
    creds = tuple(credentials)
    target = request['target']
    route = dict(account_id=target['account_id'], agent_id=request['agent_id'], grant_id=grant_id)
    with registry.policies['authenticated'](creds, **route) as (tx, device):
        grants = {key: resolve(registry, tx, device, creds, key)
                  for key in dict.fromkeys((grant_id, *sources))}
        primary = grants[grant_id]
        stamp = now()
        handoffs.receive('H02', request, session=device, authority=primary.authority, now=stamp)
        purpose = primary.terms['purpose']
        if (primary.source != target['source_ref'] or any(
                access.terms['purpose'] != purpose for access in grants.values())):
            raise PermissionError
        valid, known = (datetime.fromisoformat(request[k]) for k in ('valid_at', 'known_at'))
        if known > stamp:
            raise ValueError('future knowledge')
        until = _deadline(registry, tx, device, request, grants)
        parts = {key: _part(request, access) for key, access in grants.items()}
        required = request['required_read_ids']
        # A single statement joins receipts and values. A newer observation
        # with unchanged fields still contributes its own read ID and time.
        rows = tx.connection.execute('''
            SELECT i.grant_id,i.evidence_id,i.source_ref,i.revision,i.field,i.sealed,
                   upper(i.effective),r.read_id,r.observed_at,
                   r.partial OR cardinality(r.item_ids) <> count(*) OVER (PARTITION BY r.read_id)
            FROM evidence_item i JOIN evidence_read r
              ON i.evidence_id = ANY(r.item_ids) AND r.grant_id=i.grant_id
            WHERE i.subject=%s AND i.purpose=%s AND i.grant_id=ANY(%s)
              AND i.effective @> %s::timestamptz AND i.recorded_at<=%s
              AND r.read_id=ANY(%s) AND r.applied_at<=%s AND r.purpose=i.purpose
              AND NOT EXISTS (SELECT 1 FROM prevention.evidence_end e
                  WHERE (e.forgotten AND e.identity_key=i.identity_key)
                     OR (e.ended_at<=%s AND e.effective @> %s::timestamptz AND
                        (e.identity_key=i.claim_key OR (e.identity_key=i.family_key
                                                       AND i.revision<e.before_revision))))
            ORDER BY r.observed_at DESC,r.applied_at DESC,r.read_id,i.field
            ''', (primary.source, purpose, list(grants), valid, known, required, known, known, valid))
        seen, matched, announced, unknowns = set(), set(), set(), set()
        groups = {}
        for key, item, source, revision, field, sealed, end, read_id, observed, partial_read in rows:
            if partial_read:
                unknowns.add('incomplete_fields')
            access, part = grants[key], parts[key]
            if source != access.source:
                raise PermissionError
            if source == primary.source and revision != target['source_revision']:
                unknowns.add('target_revision')
                continue
            matched.add(read_id)
            if read_id not in part['applied_read_ids']:
                part['applied_read_ids'].append(read_id)
            if item in seen:
                continue
            seen.add(item)
            if end and end > stamp:
                until = min(until, end)
            part['evidence_ids'].append(str(item))
            content = store.unpack(registry.google.vault, sealed)
            provenance = dict(owner_id=tx.scope.owner_id, account_id=tx.scope.account_id,
                              source_ref=source, source_revision=int(revision))
            if access.operation == 'calendar':
                group = (key, read_id)
                if group not in groups:
                    groups[group] = dict(provenance, read_id=read_id, observed_at=observed.isoformat(), values={})
                    part['observed_states'].append(groups[group])
                groups[group]['values'][field] = content['value']
            else:
                name, _, leaf = field.partition('.')
                value = content['value']
                values = {name: {leaf: value} if leaf else value}
                kind = 'quotation' if content['quoted'] else 'announcement'
                part['claims'].append(dict(speaker=content['speaker'], kind=kind, provenance=provenance,
                                           values=values, subject=primary.source, source_field=field,
                                           evidence_id=str(item)))
                if field == 'body.start' and kind != 'quotation':
                    announced.add(datetime.fromisoformat(value))
        if not required or matched != set(required):
            unknowns.add('missing_read')
        if not parts[grant_id]['evidence_ids']:
            unknowns.add('missing_target')
        conflicts = ['announcement.start'] if len(announced) > 1 else []
        for key, part in parts.items():
            part.update(valid_until=until.isoformat(), unknowns=sorted(unknowns), conflicts=conflicts)
            handoffs.receive('H02Reply', part, session=device, authority=grants[key].authority, now=now())
        if until <= now():
            raise PermissionError
        return Evidence(tuple(parts.values()))


def at_use(registry, credentials, request, result, **route):
    """A delivered answer is not permission. Recheck identity, evidence and expiry at use."""
    if not result.replies or datetime.fromisoformat(result.replies[0]['valid_until']) <= now():
        raise PermissionError
    current = query(registry, credentials, request, **route)
    if result != current:
        raise PermissionError
    return current
