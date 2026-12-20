"""Keep C03's registered scheduler and the HTTP reader on the same user decisions."""
from server.calendar.decision.module import CalendarDecision, _state
from server.calendar.decision.snapshot import Snapshot
from server.state import now

from .current import Stale, current


def blocked(tx):
    # Personal calendar time changes in this connected account and agent only.
    return tx.connection.execute("""SELECT 1 FROM prevention.proposal_response
        WHERE choice='block_topic' LIMIT 1""").fetchone() is not None


class UserSnapshot(Snapshot):
    @staticmethod
    def _current(tx, request):
        row = Snapshot._current(tx, request)
        if not row or blocked(tx):
            return None
        prior = tx.connection.execute('''SELECT p.choice,p.wake_at
            FROM calendar_intervention i JOIN prevention.proposal_response p
              ON p.proposal_id=i.proposal_id AND p.revision=i.proposal_revision
            WHERE i.opportunity_id=%s''', (request.opportunity_id,)).fetchone()
        if prior:
            choice, wake = prior
            if choice != 'later' or now() < wake or row[2] < wake:
                return None
        return row


class UserCalendar(CalendarDecision):
    def __init__(self, registry):
        super().__init__(registry)
        self.snapshot = UserSnapshot(registry)

    def decide(self, credentials, request, **timing):
        creds = tuple(credentials)
        result = super().decide(creds, request, **timing)
        if not result or result['decision'] != 'notify_now':
            return result
        # A user deferral can preserve a corrected draft. Never return C03's
        # default interval or a concurrent replacement as the newly woken card.
        card = self.current(creds, request)
        if card and card['proposal_revision'] == result['proposal_revision']:
            return card
        return None

    def current(self, credentials, request):
        """Use the same permitted revision, including owner edits, on both surfaces."""
        creds = tuple(credentials)
        with self.snapshot._scope(creds, request) as (tx, device, _):
            state = _state(tx, request)
            if (not state or state.binding != request.binding or state.decision != 'notify_now'
                    or not self.snapshot._current(tx, request)):
                return None
            try:
                return current(self.registry, tx, device, creds, state.proposal_id)[0]
            except Stale:
                return None
