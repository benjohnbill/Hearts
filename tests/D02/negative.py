"""D02 negative: withhold every stale output.

Hypothesis: a rejection on the PC, a session revocation or an account change
during the delay gives displays 0 and opens 0. A missing wake stays accepted or
unknown, never a failure and never a second send. Only a definite FCM rejection
is a confirmed failure. Without delivery authority, or when the check cannot
run, the phone uses the list only.
"""
from unittest import TestCase

if __name__ != '__main__':
    from server.gates import Ref, prevent
    from server.access import sessions
    from tests.D02.harness import EXPIRES, SCOPE, Case, Phone, datetime
else:
    Case = TestCase


class Negative(Case):
    def delayed(self):
        self.enqueue()
        self.assertEqual(self.send(), 'accepted')
        self.assertFalse(self.phone.arrivals)

    def assertWithheld(self):
        self.assertEqual(self.phone.displays, [])
        self.assertFalse(self.phone.visible)
        self.assertIsNone(self.phone.open(self.reference))
        self.assertEqual(self.phone.opens, [])

    def test_rejection_during_delay(self):
        self.delayed()
        self.reject_on_pc()
        self.fcm.flush()
        self.assertEqual(len(self.phone.arrivals), 1)
        self.assertWithheld()
        # A display reported after the decision closed is refused.
        self.assertNotEqual(self.phone.report(self.reference, 'displayed'), 200)
        self.registry.outbox.withdraw(SCOPE, self.record['delivery_id'])
        self.fcm.flush()
        self.assertNotIn('displayed', self.receipts())
        print('D02 negative: rejected during delay, arrivals 1, displays 0, opens 0')

    def test_session_revoked_during_delay(self):
        self.delayed()
        with self.db.transaction(self.owner()) as tx:
            prevent(tx, Ref('session', self.device))
        self.fcm.flush()
        self.assertWithheld()
        print('D02 negative: session revoked during delay, displays 0')

    def test_account_changed_during_delay(self):
        self.delayed()
        _, other = sessions.sign_in(self.db, 'other-user', datetime.fromisoformat(EXPIRES))
        self.phone.credential = other  # The phone now belongs to a different owner.
        self.fcm.flush()
        self.assertWithheld()
        self.assertEqual(self.phone.check(self.reference), 404)
        print('D02 negative: account changed during delay, displays 0, reference unknown to new owner')

    def test_other_device_of_the_owner_cannot_check(self):
        self.delayed()
        _, second = sessions.sign_in(self.db, SCOPE.owner_id, datetime.fromisoformat(EXPIRES))
        self.assertEqual(Phone(self.url, second).check(self.reference), 404)

    def test_missing_wake_is_not_failure_or_delivery(self):
        for mode, expected in (('drop', 'accepted'), ('unavailable', 'unknown'), ('slow', 'unknown')):
            with self.subTest(mode=mode):
                self.setUp()
                self.fcm.mode = mode
                self.enqueue()
                self.assertEqual(self.send(), expected)
                self.assertEqual(self.send(), expected)
                self.assertEqual(len(self.fcm.calls), 1)
                self.fcm.flush()
                self.assertEqual(self.phone.arrivals, [])
                self.assertEqual(self.receipts(), [])
        print('D02 negative: missing wake recorded as accepted or unknown, resends 0, displays 0')

    def test_only_definite_rejection_is_confirmed_failure(self):
        self.fcm.mode = 'unregistered'
        self.enqueue()
        self.assertEqual(self.send(), 'confirmed_failure')
        # A signed-in device that never registered an FCM address: nothing is sent.
        self.setUp()
        self.device, _ = sessions.sign_in(self.db, SCOPE.owner_id, datetime.fromisoformat(EXPIRES))
        self.record['device_session'] = self.device
        self.current = dict(self.current, device_sessions=[self.device], delivery_session=self.device)
        self.enqueue()
        before = len(self.fcm.calls)
        self.assertEqual(self.send(), 'confirmed_failure')
        self.assertEqual(len(self.fcm.calls), before)

    def test_no_delivery_authority_means_list_only(self):
        self.delayed()
        del self.registry.policies['delivery']
        self.fcm.flush()
        self.assertWithheld()
        self.assertEqual(self.phone.lists, [self.reference])
        self.assertEqual(self.receipts(), ['list_only', 'suppressed'])
        print('D02 negative: no delivery authority, list only, displays 0')

    def test_unreachable_check_means_list_only(self):
        self.delayed()
        self.phone.url = 'http://127.0.0.1:9'
        self.fcm.flush()
        self.assertEqual(self.phone.displays, [])
        self.assertEqual(self.phone.lists, [self.reference])
        print('D02 negative: check unreachable, list only, displays 0')

    def test_browser_and_foreign_posts_are_refused(self):
        self.delayed()
        status, _ = self.phone.call('POST', f'/v1/fcm/wakes/{self.reference}/receipts', {'event': 'displayed'},
                                    headers={'Origin': 'https://example.invalid'})
        self.assertEqual(status, 403)
        self.assertEqual(self.phone.call('GET', '/v1/fcm/wakes/not-a-reference')[0], 404)
        self.assertEqual(Phone(self.url, 'unknown-session').check(self.reference), 403)
        with self.assertRaises(PermissionError):
            self.registry.push_transports['fcm'].send(self.device, {'reference': self.reference, 'title': 'x'})


if __name__ == '__main__':
    from tests.K03.fixture import cluster, compose
    with cluster():
        compose('run', '--rm', '-T', 'api', 'python', '-m', 'unittest', '-v', 'tests.D02.negative')
