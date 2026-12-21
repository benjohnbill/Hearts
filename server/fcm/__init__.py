"""D02 FCM adapter for the K10 outbox. Forward only the opaque reference.

The message has no notification part, so Android cannot show anything before
the app checks. Acceptance by FCM is not delivery, and a missing wake is not
failure: only a definite FCM rejection is a confirmed failure.
"""
import json
from collections.abc import Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

import psycopg

from server.state import Transaction

# FCM HTTP v1 error codes that prove this message was not and will not be delivered.
REJECTED = frozenset({'UNREGISTERED', 'INVALID_ARGUMENT', 'SENDER_ID_MISMATCH'})


def reference_of(wake: dict) -> str:
    if set(wake) != {'reference'}:
        raise PermissionError('a wake carries only its opaque reference')
    reference = wake['reference']
    if not isinstance(reference, str) or str(UUID(reference)) != reference:
        raise PermissionError('opaque reference expected')
    return reference


def _rejected(error: HTTPError) -> bool:
    try:
        detail = json.loads(error.read(65536))['error']
    except (ValueError, KeyError, TypeError, OSError):
        return False
    codes = {item.get('errorCode') for item in detail.get('details', []) if isinstance(item, dict)}
    codes.add(detail.get('status'))
    return bool(codes & REJECTED)


class FcmTransport:
    """PushTransport. `authorize` returns the Authorization header value for one call."""

    def __init__(self, database, endpoint: str, authorize: Callable[[], str], *, timeout: float = 10):
        self.database = database
        self.endpoint = endpoint
        self.authorize = authorize
        self.timeout = timeout

    def _call(self, function, *args):
        with psycopg.connect(self.database.dsn) as connection:
            return connection.execute(f'SELECT {function}({", ".join(["%s"] * len(args))})', args).fetchone()[0]

    def _post(self, target: str, data: dict):
        # Data only: no notification, title, body, image or link ever leaves the server.
        message = dict(token=target, data=data, android={'priority': 'high', 'ttl': '900s'})
        request = Request(self.endpoint, json.dumps({'message': message}).encode(), method='POST', headers={
            'Content-Type': 'application/json; charset=utf-8', 'Authorization': self.authorize()})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return 'accepted' if response.status == 200 else 'unknown'
        except HTTPError as error:
            with error:
                return 'confirmed_failure' if error.code in (400, 403, 404) and _rejected(error) else 'unknown'

    def send(self, device: str, wake: dict):
        reference = reference_of(wake)
        target = self._call('fcm_address', device)
        if target is None:
            return 'confirmed_failure'  # Nothing was sent: no registered address for this device.
        return self._post(target, {'reference': reference})

    def withdraw(self, device: str, wake: dict):
        reference = reference_of(wake)
        if self._call('fcm_removed', device, reference):
            return 'suppressed'
        target = self._call('fcm_address', device)
        if target is not None:
            self._post(target, {'withdraw': reference})
        # Only the device's removal report, read on a later replay, is terminal.
        return None


def enqueue(registry, tx: Transaction, record: dict, *, dedup_key: str) -> bool:
    """D04 calls this in its decision transaction to queue one FCM wake."""
    if not registry.outbox.enqueue(tx, record, dedup_key=dedup_key, transport='fcm'):
        return False
    tx.connection.execute('''
        INSERT INTO fcm_route (reference, delivery_id, device_session, account_id, agent_id)
        VALUES (%s, %s, %s, %s, %s)
    ''', (reference_of(record['wake']), record['delivery_id'], record['device_session'],
          tx.scope.account_id or '', tx.scope.agent_id))
    return True
