"""Control stays available without the execution worker, provider or model."""
from functools import partial
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from jsonschema import ValidationError
import psycopg
from pydantic import BaseModel, ConfigDict

from server.access.module import credentials
from . import store


class Issue(BaseModel):
    model_config = ConfigDict(extra='forbid')
    report_id: UUID
    category: Literal['execution_unavailable', 'incorrect_result', 'missing_result', 'other']


class ControlRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def guarded(request):
            try:
                if request.method == 'POST':
                    origins = request.headers.getlist('origin')
                    if origins or 'cookie' in request.headers or 'x-device-session' not in request.headers:
                        if origins != [request.app.state.registry.google.origin()]:
                            raise PermissionError
                response = await handle(request)
            except PermissionError:
                response = JSONResponse({'code': 'not_permitted'}, status_code=403)
            except (ValidationError, RequestValidationError):
                response = JSONResponse({'code': 'invalid_contract'}, status_code=422)
            except ValueError:
                response = JSONResponse({'code': 'stale_revision'}, status_code=409)
            except psycopg.Error:
                # Includes commit failure. Never turn an uncertain stop into a receipt.
                response = JSONResponse({'code': 'not_permitted'}, status_code=503)
            response.headers['Cache-Control'] = 'no-store'
            return response
        return guarded


def register(registry):
    registry.database.claim = partial(store.claim, registry.database)
    registry.policies.update(bind_task=store.bind_task, record_result=store.record_result)
    router = APIRouter(prefix='/v1/tasks/{task_id}', route_class=ControlRoute)

    @router.get('')
    def status(task_id: str, request: Request):
        with store.authorized(registry, credentials(request), task_id) as context:
            result = store.read(registry, *context, task_id)
        return result

    @router.get('/evidence')
    def evidence(task_id: str, request: Request):
        with store.authorized(registry, credentials(request), task_id) as context:
            return store.read(registry, *context, task_id, evidence=True)

    @router.post('/issues')
    def report(task_id: str, request: Request, body: Issue):
        with store.authorized(registry, credentials(request), task_id) as (_, _, scopes, select):
            result = store.report(select(*scopes[0]), task_id, body)
        return result

    @router.post('/stop')
    def stop(task_id: str, request: Request, body: dict):
        with store.authorized(registry, credentials(request), task_id) as context:
            result = store.stop(*context, task_id, body)
        return result

    registry.routers.append(router)
