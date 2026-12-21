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
        self.withdrawals = []
        self.visible = set()
        self.suppressed = set()
        self.outcome = 'accepted'

    def receive(self, method, path, session, body):
        _, action, device = path.split('/')
        target = device, body['reference']
        if action == 'send':
            self.received.append((device, body))
            if self.outcome != 'confirmed_failure' and target not in self.suppressed:
                self.visible.add(target)
            return 200, {'outcome': self.outcome}
        if action == 'withdraw':
            self.withdrawals.append(target)
            if target in self.visible:
                self.visible.remove(target)
                self.suppressed.add(target)
            return 200, {'outcome': 'suppressed'} if target in self.suppressed else {}
        return 404, {}

    def send(self, device, wake):
        result = request(self.url, '/send/' + device, wake)[1]['outcome']
        if result == 'reply-lost':
            raise TimeoutError
        return result

    def withdraw(self, device, wake):
        return request(self.url, '/withdraw/' + device, wake)[1].get('outcome')


class DeliveryCase(TestCase):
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


class Queue(DeliveryCase):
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


class Reassignment(DeliveryCase):
    def test_transfer_only_unattempted_current_decision(self):
        import psycopg
        from tests.K10.security import consumer

        db = self.registry.database
        db.dsn = 'host=postgres user=hearts_app'
        self.enqueue(self.record)
        successor = SCOPE._replace(agent_id='next-agent')
        self.record = dict(self.record, agent_id=successor.agent_id)
        presenter = consumer('hearts_presenter')
        presenter.policies['delivery'] = self.registry.policies['delivery']
        with self.assertRaises(PermissionError), presenter.database.transaction(successor) as tx:
            presenter.outbox.transfer(tx, self.key, dedup_key=self.key)
        next_rights = dict(authority, agent_id=successor.agent_id)
        self.registry.policies['delivery'] = lambda tx, key: (self.record, next_rights, ())
        presenter.policies['delivery'] = self.registry.policies['delivery']
        with self.assertRaises(PermissionError):
            self.box.send(SCOPE, self.key)
        with presenter.database.transaction(successor) as tx:
            presenter.outbox.transfer(tx, self.key, dedup_key=self.key)
        with db.transaction(SCOPE) as tx:
            self.assertNotIn(self.key, self.box.pending(tx))
            record = self.record
            with self.assertRaises(psycopg.errors.InsufficientPrivilege), tx.connection.transaction():
                tx.connection.execute('SELECT prevention.transfer_wake(%s, %s, %s, %s, %s, %s, %s)',
                                      (self.key, record['device_session'], record['wake']['reference'],
                                       record['proposal_id'], record['proposal_revision'],
                                       record['grant']['consent_version'], self.key))
        with db.transaction(successor) as tx:
            self.assertIn(self.key, self.box.pending(tx))
        self.phone.outcome = 'unknown'
        self.assertEqual(self.box.send(successor, self.key), 'unknown')
        self.record = dict(self.record, agent_id=SCOPE.agent_id)
        self.registry.policies['delivery'] = lambda tx, key: (self.record, authority, ())
        presenter.policies['delivery'] = self.registry.policies['delivery']
        with self.assertRaises(PermissionError), presenter.database.transaction(SCOPE) as tx:
            presenter.outbox.transfer(tx, self.key, dedup_key=self.key)
        with self.assertRaises(PermissionError):
            self.box.send(SCOPE, self.key)
        self.assertEqual(len(self.phone.received), 1)


class Delivery(DeliveryCase):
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

    def recover_removal(self):
        restarted = discover()
        restarted.push_transports['phone'] = self.phone
        with restarted.database.transaction(SCOPE) as tx:
            self.assertIn(self.key, restarted.outbox.pending_withdrawals(tx))
            self.assertNotIn(self.key, restarted.outbox.pending(tx))
        restarted.outbox.withdraw(SCOPE, self.key)
        with restarted.database.transaction(SCOPE) as tx:
            self.assertNotIn(self.key, restarted.outbox.pending_withdrawals(tx))
        self.assertFalse(self.phone.visible)
        self.assertEqual(len(self.phone.received), 1)

    def test_terminal_suppression_survives_sender_exit_after_forwarding(self):
        import subprocess
        import sys

        self.enqueue(self.record)
        crashed = subprocess.run([sys.executable, '-c', '''
import json
import os
import sys
from tests.K10.delivery import Phone, SCOPE, authority, discover

class Interrupted(Phone):
    def send(self, device, wake):
        super().send(device, wake)
        os._exit(75)

phone = Interrupted()
phone.url = sys.argv[1]
record = json.loads(sys.argv[2])
registry = discover()
registry.push_transports['phone'] = phone
registry.policies['delivery'] = lambda tx, key: (record, authority, ())
registry.outbox.send(SCOPE, record['delivery_id'])
''', self.phone.url, json.dumps(self.record)])
        self.assertEqual(crashed.returncode, 75)
        self.assertTrue(self.phone.visible)
        self.box.withdraw(SCOPE, self.key)
        self.assertFalse(self.phone.visible)

        restarted = discover()
        restarted.push_transports['phone'] = self.phone
        with restarted.database.transaction(SCOPE) as tx:
            self.assertNotIn(self.key, restarted.outbox.pending_withdrawals(tx))
            self.assertNotIn(self.key, restarted.outbox.pending(tx))
        restarted.outbox.withdraw(SCOPE, self.key)
        self.assertEqual(len(self.phone.withdrawals), 1)
        self.assertEqual(len(self.phone.received), 1)

    def test_withdrawal_survives_process_exit_after_commit(self):
        import subprocess
        import sys

        self.enqueue(self.record)
        self.assertEqual(self.box.send(SCOPE, self.key), 'accepted')
        crashed = subprocess.run([sys.executable, '-c', '''
import os
import sys
from server.bootstrap import discover
from tests.K03.examples import SCOPE
class Interrupted:
    def withdraw(self, device, wake):
        os._exit(75)
registry = discover()
registry.push_transports['phone'] = Interrupted()
registry.outbox.withdraw(SCOPE, sys.argv[1])
''', self.key])
        self.assertEqual(crashed.returncode, 75)
        self.assertTrue(self.phone.visible)
        self.recover_removal()

    def test_interrupted_late_compensation_is_discoverable(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        sending, release = Event(), Event()

        class Late(Phone):
            def send(self, device, wake):
                sending.set()
                if not release.wait(4):
                    raise TimeoutError
                return super().send(device, wake)

            def withdraw(self, device, wake):
                if release.is_set():
                    raise ConnectionError('transport lost before compensating removal')
                return super().withdraw(device, wake)

        peer = self.enterContext(Late())
        self.registry.push_transports['phone'] = peer
        self.enqueue(self.record)
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.box.send, SCOPE, self.key)
            self.assertTrue(sending.wait(3))
            try:
                self.box.withdraw(SCOPE, self.key)
            finally:
                release.set()
            with self.assertRaises(ConnectionError):
                first.result()
        self.assertTrue(peer.visible)
        self.phone = peer
        release.clear()
        self.recover_removal()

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

    def test_unknown_removal_survives_late_forwarding(self):
        self.late_forwarding('unknown')

    def test_accepted_wake_can_arrive_after_removal_and_restart(self):
        self.late_forwarding('accepted')

    def late_forwarding(self, outcome):
        class Deferred(Phone):
            def send(self, device, wake):
                self.forward = lambda: Phone.send(self, device, wake)
                if outcome == 'unknown':
                    raise TimeoutError
                return 'accepted'

        peer = self.enterContext(Deferred())
        self.registry.push_transports['phone'] = peer
        self.enqueue(self.record)
        self.assertEqual(self.box.send(SCOPE, self.key), outcome)
        self.box.withdraw(SCOPE, self.key)
        self.assertFalse(peer.visible)
        restarted = discover()
        restarted.push_transports['phone'] = peer
        peer.forward()
        self.assertTrue(peer.visible)
        with restarted.database.transaction(SCOPE) as tx:
            self.assertIn(self.key, restarted.outbox.pending_withdrawals(tx))
        restarted.outbox.withdraw(SCOPE, self.key)
        with restarted.database.transaction(SCOPE) as tx:
            self.assertNotIn(self.key, restarted.outbox.pending_withdrawals(tx))
        self.assertFalse(peer.visible)
        self.assertEqual(len(peer.received), 1)
        with self.assertRaises(PermissionError):
            restarted.outbox.send(SCOPE, self.key)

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
