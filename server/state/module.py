"""K01 progress reads stay on the control process; no worker or provider call."""
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from contracts.core import session_credentials
from server.state import now


def register(registry):
    router = APIRouter(prefix='/v1/tasks/{task_id}/steps/{step_id}')

    def read(task_id, step_id, headers, *, history):
        # The policy resolves current access from the session, not from stored progress.
        policy = registry.policies.get('progress')
        try:
            resolver = registry.policies.get('session')
            at_use = registry.policies.get('progress_at_use')
            if resolver is None or policy is None or at_use is None:
                raise PermissionError
            device = None
            credentials = session_credentials(headers.getlist('x-device-session'), headers.getlist('cookie'))
            for credential in credentials:
                resolved = resolver(credential) if credential else None
                if not resolved or resolved == credential or (device is not None and resolved != device):
                    raise PermissionError
                device = resolved
            if device is None:
                raise PermissionError
            scope, envelope = policy(device, task_id, step_id)
            if envelope['device_session'] != device:
                raise PermissionError
            with registry.database.transaction(scope) as tx:
                # The checker holds the credential and grant locks through the read.
                if at_use(tx, device, task_id, step_id, envelope, credentials=credentials) is not True:
                    raise PermissionError
                grant = envelope['grant']
                if not datetime.fromisoformat(grant['valid_from']) <= now() < datetime.fromisoformat(grant['valid_until']):
                    raise PermissionError
                records = tx.progress(task_id, step_id, envelope, history=history)
            if not records:
                return JSONResponse({'code': 'not_found'}, status_code=404)
            return records if history else records[0]
        except PermissionError:
            return JSONResponse({'code': 'not_permitted'}, status_code=403)

    @router.get('')
    def current(task_id: str, step_id: str, request: Request):
        return read(task_id, step_id, request.headers, history=False)

    @router.get('/history')
    def progress_history(task_id: str, step_id: str, request: Request):
        return read(task_id, step_id, request.headers, history=True)

    registry.routers.append(router)
