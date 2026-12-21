"""Internal read-only calendar refreshes, driven by the observation scheduler."""
from contextlib import contextmanager, nullcontext
from copy import copy
from dataclasses import dataclass
from datetime import datetime
import json
from uuid import uuid4

from contracts import handoffs
from server.evidence.access import resolve
from server.evidence.module import query
from server.evidence.store import identity, pieces
from server.google.read.module import PERIOD
from server.state import now

from .compare import Decision, compare, fingerprint


@dataclass(frozen=True)
class Refresh:
    """The scheduler supplies a strictly ordered generation and the full permitted mail set."""
    account_id: str
    agent_id: str
    opportunity_id: str
    generation: int
    refresh_id: str
    calendar: str                      # K04 processing grant IDs
    mail: tuple[str, ...]

    @property
    def grants(self):
        return (self.calendar, *self.mail)

    @property
    def binding(self):
        return fingerprint(self.refresh_id, self.generation, self.grants)

    def __post_init__(self):
        if (not isinstance(self.mail, tuple) or not self.mail or type(self.generation) is not int
                or not 0 < self.generation < 2**63 or any(not isinstance(v, str) or not v.strip()
                for v in (self.account_id, self.agent_id, self.opportunity_id, self.refresh_id, *self.grants))
                or len(set(self.grants)) != len(self.grants)):
            raise ValueError('invalid refresh')


@dataclass(frozen=True)
class Batch:
    status: str
    reason: str
    observations: tuple[dict, ...] = ()


class Superseded(Exception):
    """The next signal invalidated this round while a provider was in flight."""


def register(registry):
    registry.policies['calendar_evidence'] = CalendarEvidence(registry)


class CalendarEvidence:
    def __init__(self, registry):
        self.registry = registry

    @contextmanager
    def _scope(self, credentials, request):
        route = dict(account_id=request.account_id, agent_id=request.agent_id, grant_id=request.calendar)
        with self.registry.policies['authenticated'](credentials, **route) as (tx, device):
            access = tuple(resolve(self.registry, tx, device, credentials, g) for g in request.grants)
            if (access[0].operation != 'calendar' or any(a.operation != 'body' for a in access[1:])
                    or any(a.terms['purpose'] != 'compare' for a in access)
                    or len({a.source for a in access}) != len(access)):
                raise PermissionError
            yield tx, device, access
            if any(a.until <= now() for a in access):
                raise PermissionError

    def _collect(self, creds, request, grant, source, delivery):
        # Check the generation *inside* C01's checkpoint transactions. Checking
        # just before calling C01 permits a paused old worker to overwrite a
        # newer checkpoint. Do not hold this lock during provider I/O.
        authenticate = self.registry.policies['authenticated']

        @contextmanager
        def current_round(credentials, **route):
            with authenticate(credentials, **route) as (tx, device):
                row = self._current(tx, request)
                if not row or row[0] != 'reading' or row[3] != delivery:
                    raise Superseded
                yield tx, device

        reader = copy(self.registry.policies['google_read'])
        reader.registry = copy(self.registry)
        reader.registry.policies = dict(self.registry.policies, authenticated=current_round)
        return reader(creds, grant_id=source.authority['parent_id'], aws_grant_id=grant, signal=delivery)

    def refresh(self, credentials, request):
        """Invalidate the old round first. Never hold a transaction across provider I/O."""
        creds = tuple(credentials)
        with self._scope(creds, request) as (tx, _, access):
            db = tx.connection
            target = fingerprint(access[0].source)
            previous = db.execute('''SELECT target_key,generation,binding FROM calendar_refresh
                                     WHERE opportunity_id=%s FOR UPDATE''', (request.opportunity_id,)).fetchone()
            if previous:
                if previous[0] != target:
                    raise PermissionError
                if request.generation < previous[1]:
                    return Batch('superseded', 'older_signal')
                if request.generation == previous[1]:
                    if request.binding != previous[2]:
                        raise ValueError('refresh generation already bound')
                    return Batch('duplicate', 'already_requested')
            delivery = str(uuid4())
            db.execute('''INSERT INTO calendar_refresh
                (opportunity_id,target_key,generation,refresh_id,binding,requested_at,delivery,status,reason)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'reading','collecting')
                ON CONFLICT (owner_id,account_id,agent_id,opportunity_id)
                DO UPDATE SET generation=excluded.generation, refresh_id=excluded.refresh_id,
                              binding=excluded.binding, requested_at=excluded.requested_at,
                              delivery=excluded.delivery, reads='{}', status='reading', reason='collecting'
                ''', (request.opportunity_id, target, request.generation, request.refresh_id,
                      request.binding, now(), delivery))

        reads = []
        problem = None
        for grant, source in zip(request.grants, access):
            try:
                result = self._collect(creds, request, grant, source, delivery)
            except Superseded:
                return Batch('superseded', 'newer_signal')
            except (PermissionError, OSError):
                # K04 can refuse a connection before sending. Recheck actual
                # authority in _scope below before classifying a provider gap.
                result = None
            if (not result or result.gap or result.history_gap or not result.observation
                    or result.observation['gaps'] or result.observation['kind'] == 'delete'):
                problem = 'calendar_read_failed' if grant == request.calendar else 'mail_read_failed'
                break
            reads.append(result.observation['read_id'])

        with self._scope(creds, request) as (tx, device, access):
            row = self._current(tx, request)
            if not row:
                return Batch('superseded', 'newer_signal')
            if row[0] != 'reading':
                return Batch(row[0], row[1])
            if problem or len(set(reads)) != len(reads):
                reason = problem or 'ambiguous_read_id'
                self._finish(tx, request, 'gap', reason)
                return Batch('gap', reason)
            tx.connection.execute("""UPDATE calendar_refresh SET status='waiting', reason='missing_read',
                                     reads=%s WHERE opportunity_id=%s""", (reads, request.opportunity_id))
            return self._pending(tx, device, access, request)[0]

    @staticmethod
    def _current(tx, request):
        return tx.connection.execute('''SELECT status,reason,requested_at,delivery,reads,last_mismatch
            FROM calendar_refresh WHERE opportunity_id=%s AND binding=%s FOR UPDATE''',
            (request.opportunity_id, request.binding)).fetchone()

    @staticmethod
    def _finish(tx, request, status, reason, key=None):
        tx.connection.execute('''UPDATE calendar_refresh SET status=%s, reason=%s,
            last_mismatch=CASE WHEN %s='suppressed' THEN NULL ELSE COALESCE(%s,last_mismatch) END
            WHERE opportunity_id=%s AND binding=%s''',
            (status, reason, status, key, request.opportunity_id, request.binding))

    def _pending(self, tx, device, access, request):
        """Recover from C01's authorized checkpoints without copying source content."""
        row = self._current(tx, request)
        if not row:
            return Batch('superseded', 'not_current'), None
        status, reason, requested, delivery, reads, _ = row
        if status in ('reading', 'waiting') and requested + PERIOD <= now():
            self._finish(tx, request, 'gap', 'refresh_expired')
            return Batch('gap', 'refresh_expired'), None
        if status != 'waiting':
            if status == 'reading':
                return Batch('waiting', reason), None
            if status == 'gap':
                return Batch(status, reason), None
            return Batch('duplicate', 'already_decided'), None
        records = []
        deadline = min(requested + PERIOD, *(a.until for a in access))
        for grant, source, read_id in zip(request.grants, access, reads, strict=True):
            saved = tx.connection.execute('''SELECT sealed, next_check FROM google_read_state
                WHERE collection_id=%s AND processing_id=%s AND NOT deleted
                  AND gap IS NULL AND history_gap IS NULL''', (source.authority['parent_id'], grant)).fetchone()
            if not saved or not saved[0] or not saved[1] or saved[1] <= now():
                break
            deadline = min(deadline, saved[1])
            record = json.loads(self.registry.google.vault.decrypt(bytes(saved[0])))
            handoffs.receive('H01', record, session=device, authority=source.authority, now=now())
            if (record['delivery_id'] != delivery or record['read_id'] != read_id
                    or record['source_ref'] != source.source or record['gaps']
                    or not requested <= datetime.fromisoformat(record['observed_at']) <= now()):
                break
            keys = [identity(source.source, record['source_revision'], field)
                    for field, _ in pieces(record['values'])]
            if tx.connection.execute('''SELECT 1 FROM prevention.evidence_end
                                        WHERE forgotten AND identity_key=ANY(%s)''', (keys,)).fetchone():
                self._finish(tx, request, 'gap', 'unusable_read')
                return Batch('gap', 'unusable_read'), None
            records.append(record)
        if len(records) != len(reads):
            self._finish(tx, request, 'gap', 'checkpoint_changed')
            return Batch('gap', 'checkpoint_changed'), None
        return Batch('waiting', 'missing_read', tuple(records)), deadline

    def pending(self, credentials, request):
        """Obtain H01 records for K07 delivery after a worker restart."""
        with self._scope(tuple(credentials), request) as (tx, device, access):
            return self._pending(tx, device, access, request)[0]

    def evaluate(self, credentials, request):
        """Check K07 and consume a decision under the same K04 account lock."""
        creds = tuple(credentials)
        with self._scope(creds, request) as (tx, device, access):
            batch, deadline = self._pending(tx, device, access, request)
            if not batch.observations:
                return Decision(batch.status, batch.reason)
            records = batch.observations
            answer = self._query(tx, device, creds, request, access[0], records)
            result = compare(answer, records, deadline)
            key = None
            if result.status == 'waiting':
                # A missing B receipt is pending. A present but unusable
                # receipt (for example a forgotten Claim) is a coverage gap.
                count, = tx.connection.execute('''SELECT count(*) FROM evidence_read
                    WHERE purpose='compare' AND read_id=ANY(%s)''', ([r['read_id'] for r in records],)).fetchone()
                if count < len(records):
                    return result
                result = Decision('gap', 'unusable_read')
            if result.status == 'mismatch':
                key = fingerprint(records[0]['source_revision'],
                                  sorted((r['source_ref'], r['source_revision']) for r in records[1:]))
                if self._current(tx, request)[5] == key:
                    result = Decision('duplicate', 'same_mismatch')
            if result.valid_until and now() >= result.valid_until:
                result, key = Decision('gap', 'expired'), None
            self._finish(tx, request, result.status, result.reason, key)
            return result

    def _query(self, tx, device, creds, request, target, records):
        stamp = now().isoformat()
        scope = tx.scope
        message = dict(contract_version='1.2.0', required_extensions=[], roles=['owner'],
                       requester_id=scope.requester_id, owner_id=scope.owner_id, agent_id=scope.agent_id,
                       device_session=device, grant=target.terms, handoff='H02', direction='request',
                       opportunity_id=request.opportunity_id, valid_at=stamp, known_at=stamp,
                       target=dict(owner_id=scope.owner_id, account_id=scope.account_id,
                                   source_ref=target.source, source_revision=records[0]['source_revision']),
                       required_read_ids=[r['read_id'] for r in records])

        # K07 normally opens its own K04 transaction. Reuse this exact authenticated
        # scope so a withdrawal or new signal cannot split lookup and consumption.
        # The private view never changes the application's shared policies.
        def same_scope(credentials, *, account_id, agent_id, grant_id):
            if (credentials, account_id, agent_id, grant_id) != (
                    creds, scope.account_id, scope.agent_id, request.calendar):
                raise PermissionError
            return nullcontext((tx, device))

        view = copy(self.registry)
        view.policies = dict(self.registry.policies, authenticated=same_scope)
        return query(view, creds, message, grant_id=request.calendar, sources=request.mail)
