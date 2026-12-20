import json
from unittest import TestCase

from contracts import handoffs
from server.bootstrap import discover
from tests.K01.checks import request
from tests.K03.examples import SCOPE
from tests.K09.wire import Receiver, authority, folder, send
from tests.receiver import Loopback


class Phone(Loopback):
    """Independent HTTP observation of payloads and visible alerts, not the queue."""
    def __init__(self):
        self.received = []
        self.visible = set()
        self.outcome = 'accepted'

    def receive(self, method, path, session, body):
        _, action, device = path.split('/')
        if action == 'send':
            self.received.append((device, body))
            if self.outcome != 'confirmed_failure':
                self.visible.add((device, body['reference']))
            return 200, {'outcome': self.outcome}
        if action == 'withdraw':
            self.visible.discard((device, body['reference']))
            return 200, {}
        return 404, {}

    def send(self, device, wake):
        result = request(self.url, '/send/' + device, wake)[1]['outcome']
        if result == 'reply-lost':
            raise TimeoutError
        return result

    def withdraw(self, device, wake):
        request(self.url, '/withdraw/' + device, wake)


class Delivery(TestCase):
    def setUp(self):
        self.registry = discover()
        self.phone = self.enterContext(Phone())
        self.registry.push_transports['phone'] = self.phone
        self.record = json.loads((folder / 'accepted.json').read_text())['Delivery']
        self.record['delivery_id'] = self.id()
        self.registry.policies['delivery'] = lambda tx, key: (self.record, authority, ())
        self.box = self.registry.outbox
        self.key = self.record['delivery_id']

    def enqueue(self, record):
        with self.registry.database.transaction(SCOPE) as tx:
            self.box.enqueue(tx, record, dedup_key=self.id(), transport='phone')

    def test_dedup_is_shared_but_not_the_other_agents_delivery(self):
        db = self.registry.database
        with db.transaction(SCOPE) as tx:
            with tx.connection.transaction(force_rollback=True):
                self.box.enqueue(tx, self.record, dedup_key=self.key, transport='phone')
        with db.transaction(SCOPE) as tx:
            self.assertNotIn(self.key, self.box.pending(tx))
        self.enqueue(self.record)
        with db.transaction(SCOPE._replace(agent_id='other')) as tx:
            duplicate = dict(self.record, delivery_id='another-id', agent_id='other')
            self.assertFalse(self.box.enqueue(tx, duplicate, dedup_key=self.key, transport='phone'))
            self.assertEqual(self.box.pending(tx), [])
        without_account = dict(self.record, evidence=[])
        without_account.pop('change')
        for other in (SCOPE._replace(owner_id='different'), SCOPE._replace(account_id=None),
                      SCOPE._replace(account_id=None, owner_id='different')):
            with db.transaction(other) as tx:
                self.assertNotIn(self.key, self.box.pending(tx))
                self.assertTrue(self.box.enqueue(tx, dict(without_account, owner_id=other.owner_id),
                                                 dedup_key=self.key, transport='phone'))
                self.assertIn(self.key, self.box.pending(tx))
        self.assertEqual(self.box.send(SCOPE, self.key), 'accepted')
        self.assertEqual(self.box.send(SCOPE, self.key), 'accepted')
        self.assertEqual(len(self.phone.received), 1)

    def test_revocation_or_replacement_blocks_queued_delivery(self):
        from server.gates import Ref, prevent

        self.record = dict(self.record, device_session='revoked-phone')
        current = dict(authority, device_sessions=['revoked-phone'], delivery_session='revoked-phone')
        self.registry.policies['delivery'] = lambda tx, key: (self.record, current, ())
        self.enqueue(self.record)
        original = self.record
        self.record = dict(original, proposal_revision=2)
        with self.assertRaises(PermissionError):
            self.box.send(SCOPE, self.key)
        self.record = original
        with self.registry.database.transaction(SCOPE) as tx:
            prevent(tx, Ref('session', original['device_session']))
        with self.assertRaises(PermissionError):
            self.box.send(SCOPE, self.key)
        self.assertFalse(self.phone.received)

    def test_withdrawal_during_transport_cannot_leave_a_visible_alert(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        sending, release = Event(), Event()

        class Delayed(Phone):
            def send(self, device, wake):
                sending.set()
                if not release.wait(4):
                    raise TimeoutError
                return super().send(device, wake)

        peer = self.enterContext(Delayed())
        self.registry.push_transports['phone'] = peer
        self.enqueue(self.record)
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.box.send, SCOPE, self.key)
            self.assertTrue(sending.wait(3))
            try:
                self.assertEqual(self.box.send(SCOPE, self.key), 'unknown')
                self.box.withdraw(SCOPE, self.key)
            finally:
                release.set()
            self.assertEqual(first.result(), 'accepted')
        self.assertEqual(len(peer.received), 1)
        self.assertFalse(peer.visible)

    def test_lost_reply_and_unknown_never_dispatch_again(self):
        for outcome in ('reply-lost', 'unknown', 'confirmed_failure', None):
            with self.subTest(outcome=outcome):
                self.phone.outcome = outcome
                key = self.key + str(outcome)
                self.record = dict(self.record, delivery_id=key)
                with self.registry.database.transaction(SCOPE) as tx:
                    self.box.enqueue(tx, self.record, dedup_key=key, transport='phone')
                expected = 'confirmed_failure' if outcome == 'confirmed_failure' else 'unknown'
                self.assertEqual(self.box.send(SCOPE, key), expected)
                recovered = discover()
                recovered.push_transports['phone'] = self.phone
                recovered.policies['delivery'] = self.registry.policies['delivery']
                self.assertEqual(recovered.outbox.send(SCOPE, key), expected)
        self.assertEqual(len(self.phone.received), 4)

    def test_receiver_to_phone_and_withdrawal(self):
        with Receiver(consume=self.enqueue) as api:
            send(api, 'Delivery', handoffs.encode('Delivery', self.record), 200, 'phone-1')
        self.assertEqual(self.box.send(SCOPE, self.key), 'accepted')
        self.assertEqual(self.phone.received, [('phone-1', {'reference': '4a2dd8d1-311a-4b6a-9e83-98928887599b'})])
        self.assertTrue(self.phone.visible)
        self.box.withdraw(SCOPE, self.key)
        self.assertFalse(self.phone.visible)
