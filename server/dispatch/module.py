"""Internal calendar worker. Only server-resolved C06 decisions can reach K02."""
from dataclasses import dataclass
from datetime import datetime
from http.client import HTTPException
from uuid import uuid4

from server import cost
from server.approval.store import Authorized
from server.google.change import check, wire
from server.responses.current import Stale
from server.state import now

from . import assignment, authority


@dataclass(frozen=True)
class Ticket:
    call: cost.Call
    decision: Authorized
    sources: authority.Snapshot
    additional: tuple
    worker: str
    steps: tuple


@dataclass(frozen=True)
class Outcome:
    status: str
    attempt_id: str | None = None
    question: str | None = None


def register(registry):
    registry.policies['dispatch_calendar'] = CalendarDispatch(registry)


class CalendarDispatch:
    """Run on a worker with fresh credentials. No HTTP-supplied URLs, H06
    documents, task arguments or bearer material in durable work.
    """
    def __init__(self, registry):
        self.registry = registry

    def _claim(self, creds, task, identity, worker, additional):
        with authority.locked(self.registry, creds, task) as (tx, device):
            decision = authority.current(self.registry, tx, device, creds, task, identity)
            sources = authority.snapshot(self.registry, tx, device, creds, decision, additional)
            call = cost.for_change(decision.plan, decision.approval, attempt_id=str(uuid4()),
                                   bounded=True, simulated=True)
            steps = None

            def acquire(locked):
                nonlocal steps
                steps = assignment.claim(locked, decision, call, worker)
                return True

            if not cost.claim_change(tx, call, *sources.refs, claim=acquire):
                return None  # Commit K05's missed approval and roll back the lease.
            return Ticket(call, decision, sources, additional, worker, steps)

    def _check(self, tx, device, creds, ticket):
        call = ticket.call
        decision = authority.current(self.registry, tx, device, creds, call.task_id, call.approval_id)
        if (decision != ticket.decision or authority.snapshot(
                self.registry, tx, device, creds, decision, ticket.additional) != ticket.sources):
            raise Stale
        assignment.require_lease(tx, ticket)

    def _before_read(self, creds, ticket):
        with authority.locked(self.registry, creds, ticket.call.task_id) as (tx, device):
            self._check(tx, device, creds, ticket)

    def _record(self, creds, ticket, problem=None):
        call = ticket.call
        with authority.locked(self.registry, creds, call.task_id) as (tx, device):
            self._check(tx, device, creds, ticket)
            assignment.finish(tx, ticket, problem)
            if problem:
                # Even an unchanged calendar revision cannot revive a decision
                # invalidated by a correction in a separate mailbox.
                tx.connection.execute('''INSERT INTO prevention.missed_change
                    (operation_key,approval_id,missed_at) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING''',
                    (call.operation_key, call.approval_id, now()))
                return
            cost.dispatch(tx, call, *ticket.sources.refs, approval=ticket.decision.approval)
            history, = tx.connection.execute("""INSERT INTO access_history
                (requested_at,operation,fields,outcome) VALUES (%s,'calendar',%s,'unknown')
                RETURNING request_id""", (now(), ['start', 'end'])).fetchone()
            return history

    def _send(self, creds, ticket, connection):
        # First commit the K10 record. Then reacquire the same locks as stop,
        # check the committed binding and perform only a nonblocking first write.
        # Never wait for a provider response while holding the control lock.
        with authority.locked(self.registry, creds, ticket.call.task_id) as (tx, device):
            authority.consumed(self.registry, tx, device, creds, ticket)
            assignment.pending(tx, ticket)
            if now() >= min(ticket.call.use_by, datetime.fromisoformat(ticket.steps[-1]['next_check'])):
                raise Stale
            connection.send(ticket.sources.endpoint)

    def __call__(self, credentials, task_id, approval_id, *, worker_id, additional_mail=()):
        creds = tuple(credentials)
        ticket = self._claim(creds, task_id, approval_id, worker_id, tuple(additional_mail))
        if ticket is None:
            return Outcome('funding_unavailable')
        change = ticket.decision.approval['change']
        payload = wire.encode(ticket.call, change, ticket.sources.bindings[0].remote)
        history = None
        try:
            with wire.connect(ticket.sources.endpoint, payload) as connection:
                # Dial first. Re-read the target and the full notice range
                # only after the write socket is ready. No live route can
                # rely on the calendar condition to lock a separate mailbox.
                problem = check.inspect(self.registry, creds, ticket.sources, change,
                                        lambda: self._before_read(creds, ticket))
                if problem:
                    self._record(creds, ticket, problem)
                    return Outcome(problem.reason, question=problem.question)
                history = self._record(creds, ticket)
                self._send(creds, ticket, connection)
                status = connection.response()
        except PermissionError:
            raise
        except (OSError, HTTPException):
            if history is None:
                self._record(creds, ticket, check.Review('connection_failed'))
                return Outcome('connection_failed')
            status = 'unconfirmed'
        if status != 'unconfirmed':
            with authority.locked(self.registry, creds, task_id) as (tx, _):
                tx.connection.execute('UPDATE access_history SET outcome=%s WHERE request_id=%s',
                                      ('succeeded' if status == 'received' else 'failed', history))
        # A 200 and a lost response both require independent C08 verification.
        return Outcome(status, ticket.call.attempt_id)
