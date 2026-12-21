"""D02 positive: one checked display, a recheck on open and a confirmed removal.

Hypothesis: an opaque FCM data message for the current Proposal revision gives
send requests 1, receiver arrivals 1, displays 1 and opens 1, with no content in
the message. A redelivered wake leaves one visible alert. A withdrawal after
display removes it, and only the device's report makes the removal terminal.
"""
from unittest import TestCase

if __name__ != '__main__':
    from tests.D02.harness import Case
else:
    Case = TestCase


class Positive(Case):
    def test_new_tables_keep_row_security(self):
        import psycopg
        from tests.K10.security import check_schema

        with psycopg.connect(self.db.dsn) as connection:
            check_schema(connection)

    def test_checked_display_then_recheck_on_open(self):
        self.enqueue()
        self.assertEqual(self.send(), 'accepted')
        self.assertEqual(self.send(), 'accepted')  # The outbox never wakes twice.
        self.assertEqual(len(self.fcm.calls), 1)
        self.assertNeutral(self.fcm.calls[0])
        self.assertFalse(self.phone.arrivals, 'nothing arrives before the delayed wake')
        self.fcm.flush()
        self.assertEqual(self.phone.displays, [self.reference])
        self.assertEqual(self.phone.visible, {self.reference})
        opened = self.phone.open(self.reference)
        self.assertEqual((opened['proposal_id'], opened['proposal_revision']), ('p42', 1))
        self.assertEqual(self.receipts(), ['displayed', 'opened'])
        self.assertEqual(self.pc.responses, {})
        print('D02 positive: send requests 1, receiver arrivals 1, displays 1, opens 1, PC responses 0')

    def test_redelivered_wake_keeps_one_alert(self):
        self.enqueue()
        self.send()
        self.fcm.pending.extend(self.fcm.pending)  # FCM may deliver one message twice.
        self.fcm.flush()
        self.assertEqual(len(self.phone.arrivals), 2)
        self.assertEqual(self.phone.visible, {self.reference})
        self.assertEqual(self.receipts(), ['displayed'])
        print('D02 positive: duplicate arrival 2, visible alerts 1, displayed receipts 1')

    def test_withdrawal_after_display_is_confirmed_by_the_device(self):
        self.enqueue()
        self.send()
        self.fcm.flush()
        self.assertEqual(self.phone.visible, {self.reference})
        self.reject_on_pc()
        self.registry.outbox.withdraw(SCOPE, self.record['delivery_id'])
        with self.db.transaction(SCOPE) as tx:
            # FCM accepted the removal message, which proves nothing yet.
            self.assertIn(self.record['delivery_id'], self.registry.outbox.pending_withdrawals(tx))
        self.fcm.flush()
        self.assertFalse(self.phone.visible)
        self.registry.outbox.withdraw(SCOPE, self.record['delivery_id'])
        with self.db.transaction(SCOPE) as tx:
            self.assertNotIn(self.record['delivery_id'], self.registry.outbox.pending_withdrawals(tx))
        self.assertIsNone(self.phone.open(self.reference))
        self.assertEqual(len(self.phone.opens), 0)
        self.assertEqual(self.receipts(), ['displayed', 'suppressed', 'withdrawn'])
        self.assertNeutral(self.fcm.calls[1])
        self.assertEqual(self.fcm.calls[1]['data'], {'withdraw': self.reference})
        print('D02 positive: visible after rejection 0, opens after rejection 0, removal confirmed by device')


if __name__ != '__main__':
    from tests.K03.examples import SCOPE

if __name__ == '__main__':
    from tests.K03.fixture import cluster, compose
    with cluster():
        compose('run', '--rm', '-T', 'api', 'python', '-m', 'unittest', '-v', 'tests.D02.positive')
