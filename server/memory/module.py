"""Owner-only server policies. Inputs come from authenticated producers, never raw model output."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from functools import partial
import json
from uuid import UUID

from server.access import grants
from server.evidence.access import resolve
from server.state import now
from . import alerts, feedback, search, store


def register(registry):
    registry.policies['memory'] = partial(Memory, registry)
    registry.policies['memory_reconcile'] = store.reconcile
    alerts.register(registry)


class Memory:
    """A route, not a capability. Reauthenticate on every operation."""

    def __init__(self, registry, credentials, *, account_id, agent_id, grant_id):
        self.registry = registry
        self.credentials = tuple(credentials)
        self.route = dict(account_id=account_id, agent_id=agent_id, grant_id=grant_id)
        self.grant_id = grant_id
        self.vault = registry.google.vault

    @contextmanager
    def _session(self):
        with self.registry.policies['authenticated'](self.credentials, **self.route) as (tx, device):
            grant = grants.current(tx, self.grant_id, device=device)
            access = resolve(self.registry, tx, device, self.credentials, self.grant_id)
            yield tx, grant, device
            if access.until <= now():
                raise PermissionError

    def _preferences(self, tx, grant, device):
        # _session already verified the current grant. A user-authored setting outlives
        # its original OAuth token, never withdrawal, source removal or account scope.
        # Select individual fields, never delegate an expired generation to K07.
        fields = []
        checked = set()
        for mid, prior, expires, personal in tx.connection.execute("""
                SELECT f.memory_id, f.grant_id, (g.terms->>'valid_until')::timestamptz,
                       f.scope_kind <> 'task' AND NOT EXISTS (
                           SELECT 1 FROM memory_dependency d WHERE d.memory_id=f.memory_id
                           AND d.source_kind <> 'message')
                FROM memory_field f JOIN access_grant g USING (grant_id)
                JOIN access_grant p ON p.grant_id=g.parent_id
                WHERE f.kind='preference' AND f.purpose=%s AND f.grant_id<>%s
                  AND memory_grant_active(g.grant_id) AND p.withdrawn_at IS NULL
                  AND NOT EXISTS (SELECT 1 FROM prevention.record r
                      WHERE r.owner_id=g.owner_id AND r.account_id=g.account_id AND
                        ((r.kind='delete' AND r.subject IN (g.source_ref,p.source_ref))
                         OR (r.kind='unshare' AND r.subject IN (g.grant_id,p.grant_id))))""",
                (grant['grant']['purpose'], self.grant_id)):
            if expires <= now():
                if not personal:
                    continue
            elif prior not in checked:
                try:
                    resolve(self.registry, tx, device, self.credentials, prior)
                except PermissionError:
                    continue
                checked.add(prior)
            fields.append(mid)
        return fields

    def _evidence(self, request, sources, previous=None):
        if request is None:
            if sources:
                raise ValueError('missing H02 request')
            return None
        target = request['target']
        if (request['agent_id'] != self.route['agent_id']
                or target['account_id'] != self.route['account_id']):
            raise PermissionError
        route = dict(grant_id=self.grant_id, sources=sources)
        policies = self.registry.policies
        if previous is None:
            return policies['evidence'](self.credentials, request, **route)
        return policies['evidence_at_use'](self.credentials, request, previous, **route)

    def feedback(self, event, text, *, request=None, zone=None):
        # Only the verified Task from K07 may supply the open-ended exception's scope.
        evidence = self._evidence(request, ())
        task = request.get('task_id') if request else None
        if task and not evidence.complete:
            raise PermissionError
        with self._session() as (tx, grant, _):
            return feedback.direct(tx.connection, self.vault, grant, event, text, task, zone)

    def propose(self, conversation, language, originals):
        with self._session() as (tx, grant, device):
            return feedback.propose(tx.connection, self.vault, [grant['grant_id'], device, conversation],
                                    language, originals)

    def exception(self, event, language, *, until=None, request=None):
        """Explicit owner choice. An unanswered duration never changes the base."""
        if language not in feedback.LANG.values():
            raise ValueError('unsupported language')
        task = request.get('task_id') if request else None
        if until is None and not task:
            return 'clarify'
        if task and (until is not None or not self._evidence(request, ()).complete):
            raise PermissionError
        field = store.Field('self', 'summary.lang', language, event, 'preference',
                            scope='task' if task else 'period', until=until)
        with self._session() as (tx, grant, _):
            db = tx.connection
            db.execute('DELETE FROM prevention.memory_prompt')
            return store.write(db, self.vault, grant, field, [[event]], task=task, replace=True)

    def respond(self, conversation, challenge, event, answer):
        with self._session() as (tx, grant, device):
            return feedback.respond(tx.connection, self.vault, grant, [grant['grant_id'], device, conversation],
                                    challenge, event, answer)

    def record(self, subject, name, value, event, *, proofs=None, request=None, sources=(),
               identity=False, replace=False):
        """Trusted field producer. In derivations UUIDs (including UUID strings) reference K07.
        Supply one group per independent derivation. Never treat a read receipt as a source.
        """
        if subject == 'self' and name in ('summary.lang', 'meeting.interview'):
            raise ValueError('use feedback')
        kind = 'identity' if identity else 'fact' if proofs is None else 'derived'
        if identity and proofs is not None:
            raise ValueError('identity link requires owner input')
        field = store.Field(subject, name, value, event, kind, 'derived' if proofs is not None else 'explicit')
        evidence = self._evidence(request, sources)
        if evidence is not None and not evidence.complete:
            raise PermissionError
        allowed = {i for part in evidence.replies for i in part['evidence_ids']} if evidence else set()
        with self._session() as (tx, grant, _):
            return store.write(tx.connection, self.vault, grant, field, [[event]] if proofs is None else proofs,
                               allowed=allowed, replace=replace)

    def _read(self, request, sources, valid_at, known_at):
        evidence = self._evidence(request, sources)
        task, allowed = None, set()
        if evidence is not None:
            if valid_at is not None or known_at is not None:
                raise ValueError('H02 owns both clocks')
            valid_at, known_at = (datetime.fromisoformat(request[k]) for k in ('valid_at', 'known_at'))
            task = request.get('task_id')
            if evidence.complete:
                allowed = {i for part in evidence.replies for i in part['evidence_ids']}
        stamp = now()
        with self._session() as (tx, grant, device):
            db = tx.connection
            preferences = self._preferences(tx, grant, device)
            hits = list(store.eligible(db, self.vault, grant, valid_at or stamp, known_at or stamp,
                                       task, allowed, preferences))
            if evidence:
                hits.extend(originals(db, evidence))
        # No nested transactions while holding K04's account lock.
        if evidence:
            self._evidence(request, sources, evidence)
        return hits, evidence

    def search(self, query, *, subject=None, kind=None, limit=5, request=None, sources=(),
               valid_at=None, known_at=None):
        hits, evidence = self._read(request, tuple(sources), valid_at, known_at)
        result = search.search(hits, query, subject=subject, kind=kind, limit=limit)
        return checked(result, evidence)

    def preference(self, name='summary.lang', *, request=None, valid_at=None, known_at=None):
        hits, evidence = self._read(request, (), valid_at, known_at)
        return checked(search.preference(hits, name), evidence)

    def summary_context(self, *, request=None):
        """Only pass the language to a permitted renderer. Hold the snapshot for at_use."""
        selected = self.preference(request=request)
        if selected.status == 'missing':
            return {}, selected
        if selected.status != 'found' or selected.hits[0].value not in feedback.LANG.values():
            raise PermissionError
        return {'language': selected.hits[0].value}, selected

    def at_use(self, prior, *, query=None, **options):
        """Refresh a live decision. Use search separately for an authorized historical explanation."""
        stamp = now()
        if prior.valid_until is not None and stamp >= prior.valid_until:
            raise PermissionError
        if options.get('request'):
            options['request'] = dict(options['request'], valid_at=stamp.isoformat(), known_at=stamp.isoformat())
        if options.get('known_at') or options.get('valid_at'):
            raise PermissionError
        current = self.preference(**options) if query is None else self.search(query, **options)
        if prior != current:
            raise PermissionError
        return current

    def forget(self, mid):
        with self._session() as (tx, grant, device):
            return store.forget(tx.connection, self.grant_id, mid, self._preferences(tx, grant, device))

    def remove_source(self, ref):
        with self._session() as (tx, _, _):
            db = tx.connection
            store.mark(db, store.message(ref), 'removed')
            return store.reconcile(db)


def checked(result, evidence):
    if evidence is None:
        return result
    reply = evidence.replies[0]
    status = result.status
    if reply['conflicts']:
        status = 'conflict'
    elif not evidence.complete and status == 'found':
        status = 'incomplete'
    return replace(result, status=status, conflicts=tuple(reply['conflicts']),
                   unknowns=tuple(reply['unknowns']), valid_until=datetime.fromisoformat(reply['valid_until']))


def originals(db, evidence):
    """Join interval metadata only to fields that K07 actually returned."""
    for reply in evidence.replies:
        claims = {v['evidence_id']: v for v in reply['claims']}
        observations = {(v['source_ref'], v['source_revision'], field): value
                        for v in reply['observed_states'] for field, value in v['values'].items()}
        ids = [UUID(ref) for ref in reply['evidence_ids']]
        rows = db.execute("""SELECT evidence_id,source_ref,revision,field,lower(effective),
                                   upper(effective),recorded_at FROM evidence_item
                             WHERE evidence_id=ANY(%s::uuid[]) ORDER BY recorded_at DESC, evidence_id""",
                          (ids,)).fetchall()
        if len(rows) != len(ids):
            raise PermissionError
        for mid, source, revision, field, start, end, recorded in rows:
            claim = claims.get(str(mid))
            if claim:
                kind, speaker, subject = claim['kind'], claim['speaker'], claim['subject']
                value = claim['values']
                for part in field.split('.'):
                    value = value[part]
            else:
                kind, speaker, subject = 'observed', None, source
                value = observations[source, int(revision), field]
            if not isinstance(value, str):
                value = json.dumps(value, ensure_ascii=False)
            yield store.Hit(str(mid), subject, field, value, kind, 'k07', 'source',
                            start, end, recorded, ((source,),), speaker, int(revision))
