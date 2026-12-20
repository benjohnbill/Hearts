"""Internal API for the observation scheduler. Live routes stay disabled."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
from functools import partial
import json
from uuid import uuid4

from jsonschema import ValidationError

from contracts import handoffs
from server.gates import Ref, prevent
from server.state import now
from .records import Gap, Quota
from .wire import OfflineTransport, collect


PERIOD = timedelta(minutes=15)
KEY = 'collection_id = %s AND processing_id = %s'


@dataclass(frozen=True)
class Result:
    observation: dict | None
    last_complete: datetime | None
    next_check: datetime | None
    gap: str | None = None
    history_gap: str | None = None


def retry_at(problem):
    current = now()
    if isinstance(problem, Quota) and problem.retry_after:
        value = problem.retry_after.strip()
        try:
            if value.isascii() and value.isdecimal():
                return current + timedelta(seconds=int(value))
            advised = parsedate_to_datetime(value)
            if advised.tzinfo and advised > current:
                return advised
        except (ValueError, TypeError, OverflowError):
            pass
    return current + PERIOD


def register(registry):
    registry.policies['google_read'] = GoogleReads(registry)


class GoogleReads:
    def __init__(self, registry):
        self.registry = registry
        self.transport = None
        self.bindings = {}

    def configure_replay(self, url, bindings):
        """Server setup only. Pin one remote scope per collection grant generation."""
        if self.transport is not None:
            raise ValueError('already configured')
        for item in bindings.values():
            item.path(None)
        self.bindings = dict(bindings)
        self.transport = OfflineTransport(url)
        self.registry.policies['account_transport'] = self.transport

    def _check_route(self):
        if not self.transport or self.registry.policies.get('account_transport') is not self.transport:
            raise PermissionError

    def __call__(self, credentials, *, grant_id, aws_grant_id, signal=None):
        """Call once per clock tick or immediately with the delivery ID of a new signal."""
        self._check_route()
        binding = self.bindings.get(grant_id)
        if not binding or not aws_grant_id or signal is not None and (
                not isinstance(signal, str) or not signal.strip()):
            raise PermissionError
        read = Read(self.registry, binding, tuple(credentials), grant_id, aws_grant_id)
        with read.authorized() as (db, _, _, _):
            db.execute('''INSERT INTO google_read_state (collection_id, processing_id)
                          VALUES (%s, %s) ON CONFLICT DO NOTHING''', read.key)
            due, last, gap, history = db.execute(f'''
                SELECT next_check, last_complete, gap, history_gap FROM google_read_state
                WHERE {KEY} FOR UPDATE''', read.key).fetchone()
            if due and now() < due and (signal is None or gap == 'quota'):
                return Result(None, last, due, gap, history)
            # Invalidate earlier in-flight reads before I/O. A crash leaves the last
            # complete checkpoint intact and a new baseline due on the next tick.
            epoch, = db.execute(f'''
                UPDATE google_read_state SET epoch = epoch + 1, gap = 'refresh_pending', next_check = NULL
                WHERE {KEY} RETURNING epoch''', read.key).fetchone()

        started = now()

        def fetch(cursor):
            self._check_route()
            return self.transport.request(binding, cursor, read.send)

        delivery = signal or str(uuid4())
        try:
            try:
                result = collect(binding, fetch)
            except Gap as exc:
                if str(exc) not in ('expired_history', 'expired_sync'):
                    raise
                # Only a definitive expiration gets one new baseline. Preserve
                # evidence of the missing interval, including on another crash.
                history = str(exc)
                with read.authorized() as (db, _, _, _):
                    if not db.execute(f'''UPDATE google_read_state SET history_gap = %s
                                          WHERE {KEY} AND epoch = %s''', (history, *read.key, epoch)).rowcount:
                        raise Gap('superseded')
                result = collect(binding, fetch)
            return read.commit(epoch, delivery, result, history, started)
        except (Gap, ValidationError) as exc:
            reason = str(exc) if isinstance(exc, Gap) else 'invalid_fields'
            with read.authorized() as (db, _, _, _):
                due = retry_at(exc)
                if not db.execute(f'''UPDATE google_read_state SET gap = %s, next_check = %s
                                      WHERE {KEY} AND epoch = %s''', (reason, due, *read.key, epoch)).rowcount:
                    return Result(None, last, None, 'superseded', history)
            return Result(None, last, due, reason, history)


class Read:
    def __init__(self, registry, binding, credentials, grant_id, aws_grant_id):
        self.registry = registry
        self.binding = binding
        self.credentials = credentials
        self.key = grant_id, aws_grant_id
        self.route = dict(account_id=binding.account, agent_id=binding.agent, grant_id=grant_id)
        self.use = dict(source_ref=binding.source, operation=binding.operation, purpose=binding.purpose,
                        fields=binding.fields, data_type='calendar' if binding.operation == 'calendar' else 'mail',
                        resource_fields={(binding.owner, binding.account, binding.source): binding.fields},
                        recipient=binding.agent, channel='oauth', destination='google')
        self.send = partial(registry.policies['account_request'], credentials, **self.route,
                            aws_grant_id=aws_grant_id, **self.use)

    @contextmanager
    def authorized(self):
        """Never hold a database transaction while waiting for a response."""
        policies = self.registry.policies
        with policies['authenticated'](self.credentials, **self.route) as (tx, device):
            check = partial(policies['authority'], tx, device, credentials=self.credentials)
            check(self.key[0], **self.use)
            cloud = check(self.key[1], **dict(self.use, operation='aws', recipient='hearts',
                                             channel='internal', destination='aws'))
            if cloud['parent_id'] != self.key[0]:
                raise PermissionError
            yield tx.connection, device, cloud, tx

    def commit(self, epoch, delivery, result, history, started):
        revision, read_id, observed = result
        with self.authorized() as (db, device, authority, tx):
            if not started <= observed <= now():
                raise Gap('stale_observation')
            state = db.execute(f'''SELECT last_revision, deleted, last_complete, sealed
                                   FROM google_read_state WHERE {KEY} AND epoch = %s FOR UPDATE''',
                               (*self.key, epoch)).fetchone()
            if not state:
                raise Gap('superseded')
            previous, deleted, last, sealed = state
            if deleted and not revision.deleted:
                raise Gap('deleted_source')
            if previous and (revision.number < previous or observed < last):
                raise Gap('late_revision')
            if not db.execute('''INSERT INTO google_read_receipt (collection_id, processing_id, read_digest)
                                 VALUES (%s, %s, %s) ON CONFLICT DO NOTHING''',
                              (*self.key, sha256(read_id.encode()).digest())).rowcount:
                raise Gap('replayed_read')
            if revision.number >= 10**20:
                raise Gap('invalid_revision')
            vault = self.registry.google.vault
            if previous == revision.number and sealed:
                old = json.loads(vault.decrypt(bytes(sealed)))
                if old.get('values', {}) != revision.values or deleted != revision.deleted:
                    raise Gap('conflicting_revision')
            grant, = authority['grants']
            stamp = observed.isoformat()
            record = dict(contract_version='1.2.0', required_extensions=['source_fields.v1'],
                          handoff='H01', roles=authority['roles'], agent_id=self.binding.agent,
                          device_session=device, owner_id=self.binding.owner, requester_id=authority['requester_id'],
                          grant=grant, consent_version=grant['consent_version'], account_id=self.binding.account,
                          source_ref=revision.source, source_revision=revision.number,
                          delivery_id=delivery, read_id=read_id, occurred_at=stamp, observed_at=stamp,
                          received_at=now().isoformat(), kind='delete' if revision.deleted else 'update',
                          fields_read=list(revision.values), coverage='occurrence' if self.binding.operation == 'calendar'
                          else 'one', gaps=[history] if history else [], correction_evidence=[])
            if not revision.deleted:
                record['values'] = revision.values
            handoffs.receive('H01', record, session=device, authority=authority, now=now())
            due = now() + PERIOD
            db.execute(f'''UPDATE google_read_state SET last_revision = %s, deleted = %s, sealed = %s,
                           last_complete = %s, next_check = %s, gap = NULL WHERE {KEY}''',
                       (revision.number, revision.deleted, vault.encrypt(handoffs.encode('H01', record)),
                        observed, due, *self.key))
            if revision.deleted:
                # K04 already serializes this account and checks source deletion
                # on every grant. A sibling grant cannot bring the item back.
                prevent(tx, Ref('delete', revision.source))
                db.execute('''DELETE FROM google_read_state WHERE collection_id IN
                              (SELECT grant_id FROM access_grant WHERE source_ref = %s)''',
                           (revision.source,))
            return Result(record, observed, due, None, history)
