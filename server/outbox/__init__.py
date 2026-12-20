"""Opaque K09 wakes. Transport acceptance is not evidence of display."""
from typing import Literal, Protocol

from contracts import handoffs
from server.gates import Ref, require
from server.state import Scope, Transaction, now


Outcome = Literal['accepted', 'confirmed_failure', 'unknown']


class PushTransport(Protocol):
    def send(self, device: str, wake: dict) -> Outcome: ...
    def withdraw(self, device: str, wake: dict) -> None: ...


def _identity(tx, record):
    if (any(record[key] != getattr(tx.scope, key) for key in ('requester_id', 'owner_id', 'agent_id'))
            or ('change' in record and record['change']['account_id'] != tx.scope.account_id)):
        raise PermissionError('wrong delivery scope')
    return (record['delivery_id'], record['device_session'], record['wake']['reference'],
            record['proposal_id'], record['proposal_revision'], record['grant']['consent_version'])


class Outbox:
    def __init__(self, registry):
        self.registry = registry

    def enqueue(self, tx: Transaction, record: dict, *, dedup_key: str, transport: str):
        """Persist with the decision. The key names the shared work and material revision."""
        handoffs.validate('Delivery', record)
        return tx.connection.execute('''
            INSERT INTO prevention.delivery (delivery_id, device, reference, proposal_id, revision,
                                             consent_version, dedup_key, transport)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
        ''', (*_identity(tx, record), dedup_key, transport)).rowcount == 1

    def pending(self, tx: Transaction):
        rows = tx.connection.execute('''
            SELECT delivery_id FROM prevention.delivery WHERE outcome IS NULL AND NOT withdrawn
            ORDER BY delivery_id
        ''')
        return [key for key, in rows]

    def send(self, scope: Scope, delivery_id: str) -> Outcome:
        with self.registry.database.transaction(scope) as tx:
            require(tx)
            row = tx.connection.execute('''
                SELECT transport, outcome, delivery_id, device, reference, proposal_id, revision, consent_version
                FROM prevention.delivery WHERE delivery_id = %s AND NOT withdrawn FOR UPDATE
            ''', (delivery_id,)).fetchone()
            if not row:
                raise PermissionError('delivery unavailable')
            name, outcome, *expected = row
            if outcome:
                return outcome
            # The policy resolves current decision, access and dependencies in this transaction.
            policy = self.registry.policies.get('delivery')
            if policy is None:
                raise PermissionError('no delivery authority')
            record, authority, refs = policy(tx, delivery_id)
            device = expected[1]
            require(tx, Ref('session', device), *refs)
            handoffs.receive('Delivery', record, session=device, authority=authority, now=now())
            if _identity(tx, record) != tuple(expected):
                raise PermissionError('stale delivery')
            transport: PushTransport = self.registry.push_transports[name]
            tx.connection.execute('''
                UPDATE prevention.delivery SET outcome = 'unknown' WHERE delivery_id = %s
            ''', (delivery_id,))
        # Worker loss at any point from here on must not issue another wake.
        try:
            outcome = transport.send(device, {'reference': expected[2]})
        except OSError:
            outcome = 'unknown'
        if outcome not in ('accepted', 'confirmed_failure'):
            outcome = 'unknown'
        with self.registry.database.transaction(scope) as tx:
            withdrawn, = tx.connection.execute('''
                UPDATE prevention.delivery SET outcome = %s WHERE delivery_id = %s RETURNING withdrawn
            ''', (outcome, delivery_id)).fetchone()
        if withdrawn:
            # A concurrent withdrawal could have reached the phone before the wake.
            transport.withdraw(device, {'reference': expected[2]})
        return outcome

    def withdraw(self, scope: Scope, delivery_id: str):
        with self.registry.database.transaction(scope) as tx:
            row = tx.connection.execute('''
                UPDATE prevention.delivery SET withdrawn = true WHERE delivery_id = %s
                RETURNING transport, device, reference, outcome
            ''', (delivery_id,)).fetchone()
            if not row:
                raise PermissionError('delivery unavailable')
        name, device, reference, outcome = row
        if outcome:
            self.registry.push_transports[name].withdraw(device, {'reference': reference})
