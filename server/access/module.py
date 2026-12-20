from datetime import datetime
from functools import partial
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg
from fastapi import APIRouter, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from contracts.core import session_credentials
from server.access import authority, changes, consent, grants, progress, sessions
from server.access.google import Google
from server.state import now


class AccessRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def access(request):
            try:
                if request.method == 'POST':
                    origins = request.headers.getlist('origin')
                    if origins or 'cookie' in request.headers or 'x-device-session' not in request.headers:
                        if origins != [request.app.state.registry.google.origin()]:
                            raise PermissionError
                response = await handle(request)
                response.headers['Cache-Control'] = 'no-store'
                return response
            except (PermissionError, RequestValidationError):
                return JSONResponse({'code': 'not_permitted'}, status_code=403)
            except psycopg.Error:
                return JSONResponse({'code': 'unavailable'}, status_code=503)
        return access


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Start(Input):
    operation: Literal['sign_in']


Id = Annotated[str, Field(pattern=r'^[a-zA-Z0-9._:-]{1,128}$')]


Clock = Annotated[str, Field(pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')]


class Settings(Input):
    time_zone: str = Field(min_length=1, max_length=64)
    quiet_from: Clock
    quiet_until: Clock


class Supplied(Input):
    agent_id: Id
    purpose: Id
    item: str = Field(min_length=1, max_length=65536)
    allow_aws: bool
    valid_until: str


def expiry(value):
    try:
        end = datetime.fromisoformat(value)
    except ValueError as error:
        raise PermissionError from error
    if end.tzinfo is None or end <= now():
        raise PermissionError
    return end


SourceId = Annotated[str, Field(pattern=r'^[a-zA-Z0-9._:/-]{1,256}$')]


class Connect(Input):
    operation: Literal['connect']
    agent_id: Id
    purpose: Id
    mail_source: SourceId
    calendar_source: SourceId
    header_fields: list[Id] | None = None
    calendar_fields: list[Id] | None = None


class Route(Input):
    account_id: Id | None
    agent_id: Id
    grant_id: Id


class Disconnect(Input):
    account_id: Id
    grant_ids: list[Id]


class Capture(Input):
    operation: Literal['collect']
    data_type: Literal['file', 'screen', 'microphone', 'location']
    source_ref: Id
    purpose: Id
    agent_id: Id
    fields: list[Id] = Field(min_length=1, max_length=32)
    valid_until: str


class Processing(Route):
    operation: Literal['device', 'aws', 'model', 'share']
    purpose: Id
    recipient: Id
    channel: Id
    fields: list[Id] = Field(min_length=1, max_length=32)
    valid_until: str
    off_korea: bool = False
    dependencies: dict[Id, list[Id]] = Field(default_factory=dict)
    destination: Id | None = None


class Extend(Input):
    operation: Literal['body', 'write']
    account_id: Id
    agent_id: Id
    grant_id: Id
    fields: list[Id] | None = None


class Replace(Input):
    operation: Literal['rotate', 'companion']


class RevokeDevice(Input):
    operation: Literal['revoke']
    device_session: str = Field(min_length=1, max_length=128)


class Complete(Input):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(pattern=r'^[a-zA-Z0-9_-]{43}$')


def credentials(request):
    return session_credentials(request.headers.getlist('x-device-session'), request.headers.getlist('cookie'))


def cookie(response, name, value):
    response.set_cookie(name, value, secure=True, httponly=True, samesite='strict')


def register(registry):
    database = registry.database
    registry.google = Google()
    registry.policies['session'] = partial(sessions.resolve, database)
    registry.policies['authenticated'] = authenticate = partial(sessions.authenticated, database)
    registry.policies.update(progress=partial(progress.progress, database),
                             revoke_device=sessions.revoke_device,
                             authority=partial(authority.authority, registry),
                             prepare_account_request=partial(authority.prepare_account_request, registry),
                             account_request=partial(authority.account_request, registry),
                             progress_at_use=progress.progress_at_use, bind_progress=progress.bind_progress,
                             pending_changes=changes.pending_changes, acknowledge_change=changes.acknowledge_change)
    router = APIRouter(prefix='/v1/access', route_class=AccessRoute)

    @router.post('/start')
    def start(data: Start | Connect | Extend, request: Request, response: Response):
        choice = data.model_dump(exclude_unset=True)
        scopes = []
        if data.operation != 'sign_in':
            with sessions.scoped(database, credentials(request), choice.get('account_id'), data.agent_id) as (tx, device):
                choice.update(owner_id=tx.scope.owner_id, device_session=device)
                scopes = [grants.SCOPES[name] for name in grants.scopes(tx, choice)]
        url, verifier = registry.google.start(database, choice, scopes)
        cookie(response, '__Host-hearts_flow', verifier)
        return {'url': url}

    @router.post('/complete')
    def complete(data: Complete, request: Request, response: Response):
        verifier = request.cookies.get('__Host-hearts_flow')
        if not verifier:
            raise PermissionError
        choice, owner, expires, result = registry.google.complete(database, data.state, verifier, data.code)
        if choice['operation'] != 'sign_in':
            account = grants.connected_account(choice['owner_id'], owner)
            if choice.get('account_id', account) != account:
                raise PermissionError
            with sessions.scoped(database, credentials(request), account, choice['agent_id']) as (tx, device):
                if device != choice['device_session'] or tx.scope.owner_id != choice['owner_id']:
                    raise PermissionError
                return grants.connect(registry.google, tx, choice, result)
        device, value = sessions.sign_in(database, owner, expires)
        cookie(response, 'hearts_session', value)
        return {'owner_id': owner, 'device_session': device, 'expires_at': expires}

    @router.post('/session')
    def session(data: Replace | RevokeDevice, request: Request, response: Response):
        values = credentials(request)
        with authenticate(values, withdrawing_session=True) as (tx, device):
            if data.operation == 'revoke':
                revision = sessions.revoke_device(tx, device, data.device_session, credentials=values)
                return {'revoked': data.device_session, 'revision': revision, 'remote_cleanup': 'unknown'}
            value = (sessions.rotate(tx, device, values) if data.operation == 'rotate'
                     else sessions.issue(tx, device))
            cookie(response, 'hearts_session', value)
            return {'device_session': device}

    @router.post('/grants')
    def grant(data: Capture | Processing, request: Request):
        if len(set(data.fields)) != len(data.fields):
            raise PermissionError
        values = credentials(request)
        if data.operation == 'collect':
            with sessions.scoped(database, values, None, data.agent_id) as (tx, device):
                return consent.collect(tx, device, data, expiry(data.valid_until))
        with sessions.scoped(database, values, data.account_id, data.agent_id) as (tx, device):
            return consent.permit(registry, tx, device, data, expiry(data.valid_until))

    @router.post('/revoke')
    def revoke(data: Route, request: Request):
        with sessions.scoped(database, credentials(request), data.account_id, data.agent_id) as (tx, _):
            return changes.revoke(tx, data.grant_id)

    @router.post('/disconnect')
    def disconnect(data: Disconnect, request: Request):
        with sessions.scoped(database, credentials(request), data.account_id, 'primary') as (tx, _):
            return changes.disconnect(database, tx, data.grant_ids)

    @router.post('/items')
    def supply(data: Supplied, request: Request):
        if not data.allow_aws or not data.item.strip():
            raise PermissionError
        with sessions.scoped(database, credentials(request), None, data.agent_id) as (tx, _):
            grant = grants.store(tx, 'supplied', str(uuid4()), 'text', data.purpose, ['item'], expiry(data.valid_until),
                                 recipient=data.agent_id, destination='aws', channel='direct')
            tx.connection.execute('INSERT INTO access_item (grant_id,item) VALUES (%s,%s)',
                                  (grant['grant_id'], data.item))
            return grant

    @router.post('/items/read')
    def read_item(data: Route, request: Request):
        if data.account_id is not None:
            raise PermissionError
        with authenticate(credentials(request), **data.model_dump()) as (tx, _):
            row = tx.connection.execute('SELECT item FROM access_item WHERE grant_id = %s', (data.grant_id,)).fetchone()
            if not row:
                raise PermissionError
            return {'item': row[0]}

    @router.post('/settings')
    def update(data: Settings, request: Request):
        try:
            ZoneInfo(data.time_zone)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise PermissionError from error
        with authenticate(credentials(request)) as (tx, _):
            revision, = tx.connection.execute('''
                INSERT INTO access_settings (time_zone,quiet_from,quiet_until) VALUES (%s,%s,%s)
                ON CONFLICT (owner_id) DO UPDATE SET time_zone=excluded.time_zone, quiet_from=excluded.quiet_from,
                    quiet_until=excluded.quiet_until, revision=access_settings.revision + 1 RETURNING revision
            ''', (data.time_zone, data.quiet_from, data.quiet_until)).fetchone()
            return {'revision': revision}

    @router.get('/history')
    def history(request: Request):
        values = credentials(request)
        with authenticate(values) as (tx, _):
            routes = tx.connection.execute("SELECT account_id,agent_id FROM access_route WHERE account_id <> ''").fetchall()
        records = []
        for account, agent in routes:
            with sessions.scoped(database, values, account, agent) as (tx, _):
                for key, timestamp, operation, fields, outcome in tx.connection.execute('''
                    SELECT request_id, requested_at, operation, fields,
                           CASE WHEN outcome = 'pending' AND reply_deadline <= %s THEN 'unknown'
                                ELSE outcome END
                    FROM access_history
                ''', (now(),)):
                    records.append(dict(request_id=key, requested_at=timestamp, account_id=account, agent_id=agent,
                                        operation=operation, fields=fields, outcome=outcome))
        return sorted(records, key=lambda row: row['request_id'])

    @router.get('/settings')
    def settings(request: Request):
        values = credentials(request)
        with authenticate(values) as (tx, device):
            routes = tx.connection.execute('SELECT account_id,agent_id FROM access_route').fetchall()
            settings = tx.connection.execute('SELECT time_zone,quiet_from,quiet_until FROM access_settings').fetchone()
            devices = [key for key, in tx.connection.execute('''
                SELECT device_id FROM access_device WHERE revoked_at IS NULL AND expires_at > %s
            ''', (now(),))]
            zone, start, end = settings or (None, None, None)
            result = dict(owner_id=tx.scope.owner_id, device_session=device, grants=[], direct_edit=grants.DIRECT,
                          time_zone=zone, quiet_from=start, quiet_until=end, devices=devices,
                          model_notice=consent.MODEL_NOTICE, reconnect='/v1/access/start',
                          initial_scopes=['headers', 'calendar'])
        for account, agent in routes:
            with sessions.scoped(database, values, account or None, agent) as (tx, current):
                if current != device:
                    raise PermissionError
                result['grants'].extend(grants.all_current(tx))
        return result

    registry.routers.append(router)
