"""D02 routes for the Android delivery module. Each call rechecks current authority."""
import os
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from server.access import sessions
from server.access.module import credentials
from server.fcm import FcmTransport, enqueue, reference_of
from server.state import now


class Missing(Exception):
    pass


class Stale(Exception):
    pass


class DeliveryRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def checked(request):
            try:
                # Devices present X-Device-Session only. No browser may post here.
                if request.method == 'POST' and (request.headers.getlist('origin') or 'cookie' in request.headers
                                                 or 'x-device-session' not in request.headers):
                    raise PermissionError
                response = await handle(request)
            except (PermissionError, KeyError):
                response = JSONResponse({'code': 'not_permitted'}, status_code=403)
            except Missing:
                response = JSONResponse({'code': 'not_found'}, status_code=404)
            except Stale:
                response = JSONResponse({'code': 'stale_revision'}, status_code=409)
            except RequestValidationError:
                response = JSONResponse({'code': 'invalid_contract'}, status_code=422)
            response.headers['Cache-Control'] = 'no-store'
            return response
        return checked


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Registration(Input):
    registration: str = Field(min_length=1, max_length=4096)


class Receipt(Input):
    event: Literal['displayed', 'suppressed', 'opened', 'list_only', 'withdrawn']


def _reference(value):
    try:
        return reference_of({'reference': value})
    except (PermissionError, ValueError):
        raise Missing from None


def _route(registry, creds, reference):
    with registry.policies['authenticated'](creds) as (tx, device):
        row = tx.connection.execute('''
            SELECT delivery_id, device_session, account_id, agent_id FROM fcm_route WHERE reference = %s
        ''', (reference,)).fetchone()
    # Another device or another owner learns nothing about the reference.
    if not row or row[1] != device:
        raise Missing
    return row


@contextmanager
def _scoped(registry, creds, reference):
    delivery_id, device, account, agent = _route(registry, creds, reference)
    with sessions.scoped(registry.database, creds, account or None, agent) as (tx, current):
        if current != device:
            raise PermissionError
        row = tx.connection.execute('''
            SELECT device, reference, proposal_id, revision, consent_version, outcome, withdrawn
            FROM prevention.delivery WHERE delivery_id = %s
        ''', (delivery_id,)).fetchone()
        if not row or row[:2] != (device, reference):
            raise Missing
        yield tx, delivery_id, device, row


@contextmanager
def _current(registry, creds, reference):
    """Display and open: the decision, its revision, rights and session must all still hold."""
    with _scoped(registry, creds, reference) as (tx, delivery_id, device, row):
        *identity, outcome, withdrawn = row
        if withdrawn or outcome == 'confirmed_failure':
            raise Stale
        # D04 supplies the current decision. Without it nothing is displayed: list only.
        if registry.outbox._current(tx, delivery_id) != (delivery_id, *identity):
            raise Stale
        yield tx, device, {'reference': reference, 'proposal_id': identity[2], 'proposal_revision': identity[3]}


def _record(tx, reference, device, event):
    inserted = tx.connection.execute('''
        INSERT INTO fcm_receipt (reference, device_session, event, recorded_at)
        VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
    ''', (reference, device, event, now())).rowcount
    return {'reference': reference, 'event': event, 'outcome': 'recorded' if inserted else 'duplicate'}


def _authorization():
    from google.auth import default
    from google.auth.transport.requests import Request as Refresh

    found, _ = default(scopes=['https://www.googleapis.com/auth/firebase.messaging'])

    def authorize():
        if not found.valid:
            found.refresh(Refresh())
        return 'Bearer ' + found.token
    return authorize


def register(registry):
    registry.fcm_enqueue = lambda tx, record, *, dedup_key: enqueue(registry, tx, record, dedup_key=dedup_key)
    # Live FCM only when an operator configures the project and its service identity.
    project = os.environ.get('HEARTS_FCM_PROJECT')
    if project:
        registry.push_transports['fcm'] = FcmTransport(
            registry.database, f'https://fcm.googleapis.com/v1/projects/{project}/messages:send', _authorization())

    router = APIRouter(prefix='/v1/fcm', route_class=DeliveryRoute)

    @router.post('/registrations')
    def register_device(data: Registration, request: Request):
        with registry.policies['authenticated'](credentials(request)) as (tx, device):
            tx.connection.execute('''
                INSERT INTO fcm_registration (device_session, address, registered_at) VALUES (%s, %s, %s)
                ON CONFLICT (owner_id, device_session) DO UPDATE SET
                    address = excluded.address, registered_at = excluded.registered_at
            ''', (device, data.registration, now()))
        return {'device_session': device, 'outcome': 'registered'}

    @router.get('/wakes/{reference}')
    def check(reference: str, request: Request):
        with _current(registry, credentials(request), _reference(reference)) as (_, _, result):
            return result

    @router.post('/wakes/{reference}/receipts')
    def receipt(reference: str, data: Receipt, request: Request):
        reference, creds = _reference(reference), credentials(request)
        if data.event in ('displayed', 'opened'):
            # A display or open reported after withdrawal is refused, so the device removes it.
            with _current(registry, creds, reference) as (tx, device, _):
                return _record(tx, reference, device, data.event)
        with _scoped(registry, creds, reference) as (tx, _, device, _row):
            return _record(tx, reference, device, data.event)

    registry.routers.append(router)
