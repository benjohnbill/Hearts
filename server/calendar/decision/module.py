"""C03 scheduler policy. No Task, approval, notification transport or provider writes."""
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from server.calendar.evidence.compare import fingerprint
from server.calendar.evidence.module import Batch
from server.state import now

from .proposal import intervention, proposal
from .snapshot import Snapshot


def register(registry):
    registry.policies['calendar_decision'] = CalendarDecision(registry)


class State(NamedTuple):
    binding: bytes
    decision: str
    reason: str
    wake_at: datetime | None
    valid_until: datetime | None
    proposal_id: str
    revision: int
    material: bytes | None
    sources: bytes | None


def _state(tx, request):
    row = tx.connection.execute('''SELECT binding,decision,reason,wake_at,valid_until,
            proposal_id::text,proposal_revision,material,sources FROM calendar_intervention
            WHERE opportunity_id=%s FOR UPDATE''', (request.opportunity_id,)).fetchone()
    return State(*row) if row else None


def _save(tx, request, decision, reason, *, wake=None, until=None, material=None, sources=None, revision=0):
    # Keep the last material key through a temporary gap or another meeting.
    # A genuinely resolved mismatch ends the candidate.
    return tx.connection.execute('''INSERT INTO calendar_intervention
        (opportunity_id,binding,decision,reason,wake_at,valid_until,material,sources,proposal_revision)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (owner_id,account_id,agent_id,opportunity_id) DO UPDATE SET
            binding=excluded.binding, decision=excluded.decision, reason=excluded.reason,
            wake_at=excluded.wake_at, valid_until=excluded.valid_until,
            material=CASE WHEN excluded.decision='suppress' THEN NULL
                          ELSE COALESCE(excluded.material,calendar_intervention.material) END,
            sources=COALESCE(excluded.sources,calendar_intervention.sources),
            proposal_revision=GREATEST(calendar_intervention.proposal_revision,excluded.proposal_revision)
        RETURNING proposal_id::text,proposal_revision''',
        (request.opportunity_id, request.binding, decision, reason, wake, until,
         material, sources, revision)).fetchone()


def _keys(result, records):
    # Repeated notices of the same change do not deserve another interruption.
    # A different evidence set still needs a new, separately addressable revision.
    material = fingerprint(records[0]['source_ref'], result.target_revision,
                           result.announced_start.astimezone(UTC).isoformat())
    sources = fingerprint(sorted((r['source_ref'], r['source_revision']) for r in records))
    return material, sources


class CalendarDecision:
    def __init__(self, registry):
        self.registry = registry
        self.snapshot = Snapshot(registry)

    def wake(self, credentials, request):
        """Use one stable Refresh per wake. Independent new signals go to C02.refresh."""
        creds = tuple(credentials)
        with self.snapshot._scope(creds, request) as (tx, _, _):
            state = _state(tx, request)
            if not state or not state.wake_at or now() < state.wake_at:
                return Batch('deferred', 'not_due')
            # Do not supersede a post-meeting read while K07 is still applying it.
            started, = tx.connection.execute('''SELECT requested_at FROM calendar_refresh
                WHERE opportunity_id=%s''', (request.opportunity_id,)).fetchone()
            if started >= state.wake_at:
                return Batch('duplicate', 'already_requested')
        # C02 fences older workers and rechecks access. No lock spans provider I/O.
        return self.registry.policies['calendar_evidence'].refresh(creds, request)

    def decide(self, credentials, request, *, in_meeting=False, meeting_end=None):
        """Return a new H03 once. None means wait, duplicate or superseded."""
        creds = tuple(credentials)
        with self.snapshot._scope(creds, request) as (tx, device, access):
            row = self.snapshot._current(tx, request)
            if not row:
                return None
            state = _state(tx, request)
            wake = state.wake_at if state else None
            stamp = now()
            if in_meeting and (meeting_end is None or meeting_end <= stamp):
                meeting_end = wake if wake and wake > stamp else stamp + timedelta(minutes=15)
            compared = None
            opted_in = self.registry.policies.get('interview_opted_in')
            if (meeting_end and meeting_end > stamp
                    and (not wake or state.reason == 'meeting') and opted_in and opted_in(tx)):
                # Inspect the current authorized pair before skipping only a meeting wait.
                inspected = self.snapshot.inspect(tx, device, creds, request, access)
                if self.registry.policies['interview_exception'](tx, *inspected):
                    compared = inspected
                    meeting_end = wake = None
            if meeting_end and meeting_end > stamp and (not wake or meeting_end > wake):
                _save(tx, request, 'defer', 'meeting', wake=meeting_end)
                return intervention(tx.scope, device, request, access[0].terms, 'defer',
                                    '회의가 끝나면 공지와 일정을 다시 확인할게요.',
                                    wake_on=meeting_end.isoformat())
            if wake and (stamp < wake or row[2] < wake):
                return None

            result, records = compared or self.snapshot.inspect(tx, device, creds, request, access)
            if result.status in ('waiting', 'superseded'):
                return None
            if result.status == 'mismatch':
                card = proposal(records[0], result)
                if card:
                    material, sources = _keys(result, records)
                    same = state is not None and state.material == material
                    if same and state.binding == request.binding and state.decision == 'notify_now':
                        return None
                    revision = state.revision if state else 0
                    if not same or state.sources != sources:
                        revision += 1
                    identity, revision = _save(tx, request, 'notify_now', result.reason,
                                               until=result.valid_until, material=material, sources=sources,
                                               revision=revision)
                    if same:
                        return None
                    return intervention(tx.scope, device, request, access[0].terms, 'notify_now',
                                        records=records, proposal_id=identity, proposal_revision=revision,
                                        valid_until=result.valid_until.isoformat(), **card)
            if result.status == 'suppressed':
                decision, reason = 'suppress', '공지와 캘린더의 시작 시각이 이미 같아요.'
            else:
                decision, reason = 'uncertain', '공지와 일정을 대조할 근거가 충분하지 않아요.'
                if result.status == 'mismatch':
                    reason = '참석자 또는 반복 일정에 미치는 영향을 먼저 확인해야 해요.'
            code = 'needs_scope' if result.status == 'mismatch' else result.reason
            if state and (state.binding, state.decision, state.reason) == (request.binding, decision, code):
                return None
            # A resolution before the first Proposal has no client card. Later,
            # publish a newer suppression so even a delayed card cannot reopen it.
            retired = {}
            if decision == 'suppress' and state and state.material is not None:
                retired = dict(proposal_id=state.proposal_id, proposal_revision=state.revision + 1)
            _save(tx, request, decision, code, revision=retired.get('proposal_revision', 0))
            return intervention(tx.scope, device, request, access[0].terms, decision, reason,
                                records if decision == 'suppress' else (), status=code, **retired)

    def current(self, credentials, request):
        """Rebuild the committed private Proposal after restart, without notifying again."""
        creds = tuple(credentials)
        with self.snapshot._scope(creds, request) as (tx, device, access):
            state = _state(tx, request)
            if (not state or state.binding != request.binding or state.decision != 'notify_now'
                    or state.valid_until <= now()):
                return None
            result, records = self.snapshot.inspect(tx, device, creds, request, access)
            if result.status != 'mismatch' or _keys(result, records) != (state.material, state.sources):
                return None
            card = proposal(records[0], result)
            if card:
                return intervention(tx.scope, device, request, access[0].terms, 'notify_now',
                                    records=records, proposal_id=state.proposal_id,
                                    proposal_revision=state.revision,
                                    valid_until=min(result.valid_until, state.valid_until).isoformat(), **card)
