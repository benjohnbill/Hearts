"""Opaque K09 wakes. Transport acceptance is not evidence of display."""
from typing import Literal, Protocol

from contracts import handoffs
from server.gates import Ref, require
from server.state import Scope, Transaction, now


Outcome = Literal['accepted', 'confirmed_failure', 'unknown']


class PushTransport(Protocol):
    def send(self, device: str, wake: dict) -> Outcome: ...
    def withdraw(self, device: str, wake: dict) -> Literal['suppressed'] | None:
        """Return suppressed only if no visible alert remains and no late display is possible."""
        ...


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

    def _current(self, tx, delivery_id):
        # D04 resolves the decision, rights and dependencies under the account lock.
        policy = self.registry.policies.get('delivery')
        if policy is None:
            raise PermissionError('no delivery authority')
        record, authority, refs = policy(tx, delivery_id)
        handoffs.receive('Delivery', record, session=authority['delivery_session'], authority=authority, now=now())
        if record['delivery_id'] != delivery_id:
            raise PermissionError('wrong delivery')
        require(tx, Ref('session', record['device_session']), *refs)
        return _identity(tx, record)

    def transfer(self, tx: Transaction, delivery_id: str, *, dedup_key: str):
        """D04 uses a hearts_presenter transaction and resolves the current successor under lock."""
        require(tx)
        identity = self._current(tx, delivery_id)
        moved, = tx.connection.execute('''
            SELECT prevention.transfer_wake(%s, %s, %s, %s, %s, %s, %s)
        ''', (*identity, dedup_key)).fetchone()
        if not moved:
            raise PermissionError('delivery unavailable')

    def pending(self, tx: Transaction):
        rows = tx.connection.execute('''
            SELECT delivery_id FROM prevention.delivery WHERE outcome IS NULL AND NOT withdrawn
            ORDER BY delivery_id
        ''')
        return [key for key, in rows]

    def pending_withdrawals(self, tx: Transaction):
        """D04 replays only the idempotent removal until suppression is terminal."""
        rows = tx.connection.execute('''
            SELECT delivery_id FROM prevention.delivery
            WHERE withdrawn AND outcome IS NOT NULL AND NOT removed ORDER BY delivery_id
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
            if self._current(tx, delivery_id) != tuple(expected):
                raise PermissionError('stale delivery')
            device = expected[1]
            transport: PushTransport = self.registry.push_transports[name]
            tx.connection.execute('''
                UPDATE prevention.delivery SET outcome = 'unknown', in_flight = true WHERE delivery_id = %s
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
                UPDATE prevention.delivery SET outcome = %s, in_flight = false
                WHERE delivery_id = %s RETURNING withdrawn
            ''', (outcome, delivery_id)).fetchone()
        if withdrawn:
            # A concurrent withdrawal could have reached the phone before the wake.
            self.withdraw(scope, delivery_id)
        return outcome

    def withdraw(self, scope: Scope, delivery_id: str):
        with self.registry.database.transaction(scope) as tx:
            row = tx.connection.execute('''
                UPDATE prevention.delivery SET withdrawn = true WHERE delivery_id = %s
                RETURNING transport, device, reference, outcome, in_flight, removed
            ''', (delivery_id,)).fetchone()
            if not row:
                raise PermissionError('delivery unavailable')
        name, device, reference, outcome, in_flight, removed = row
        if outcome is None or removed:
            return
        result = self.registry.push_transports[name].withdraw(device, {'reference': reference})
        # Neither transport acceptance nor a removal acknowledgement rules out late display.
        if not in_flight and (outcome == 'confirmed_failure' or result == 'suppressed'):
            with self.registry.database.transaction(scope) as tx:
                tx.connection.execute('UPDATE prevention.delivery SET removed = true WHERE delivery_id = %s',
                                      (delivery_id,))
