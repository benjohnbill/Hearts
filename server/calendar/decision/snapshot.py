"""A non-consuming view of C02 for decisions and display under one K04 lock."""
from server.state import now
from server.calendar.evidence.compare import Decision, compare
from server.calendar.evidence.module import CalendarEvidence


class Snapshot(CalendarEvidence):
    @staticmethod
    def _current(tx, request):
        # C02.evaluate consumes its own one-shot mismatch, not a Proposal.
        # A completed comparison still needs the same C01 checkpoint, deletion
        # and K07 checks as a pending comparison. Never reset its stored status.
        row = CalendarEvidence._current(tx, request)
        if row and row[0] in ('mismatch', 'suppressed', 'duplicate'):
            return ('waiting', *row[1:])
        return row

    def inspect(self, tx, device, creds, request, access):
        batch, deadline = self._pending(tx, device, access, request)
        records = batch.observations
        if not records:
            return Decision(batch.status, batch.reason), ()
        answer = self._query(tx, device, creds, request, access[0], records)
        result = compare(answer, records, deadline)
        if result.status == 'waiting':
            count, = tx.connection.execute('''SELECT count(*) FROM evidence_read
                WHERE purpose='compare' AND read_id=ANY(%s)''', ([r['read_id'] for r in records],)).fetchone()
            if count == len(records):
                return Decision('gap', 'unusable_read'), ()
        if result.valid_until and result.valid_until <= now():
            return Decision('gap', 'expired'), ()
        if result.status == 'mismatch' and answer.observed_states[0]['values'] != records[0]['values']:
            return Decision('gap', 'incomplete_event'), ()
        return result, records
