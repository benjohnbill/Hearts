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
            if resolver is None or policy is None:
                raise PermissionError
            device = None
            for credential in session_credentials(headers.getlist('x-device-session'), headers.getlist('cookie')):
                resolved = resolver(credential) if credential else None
                if not resolved or resolved == credential or (device is not None and resolved != device):
                    raise PermissionError
                device = resolved
            if device is None:
                raise PermissionError
            scope, envelope = policy(device, task_id, step_id)
            grant = envelope['grant']
            valid = datetime.fromisoformat(grant['valid_from']) <= now() < datetime.fromisoformat(grant['valid_until'])
            if envelope['device_session'] != device or not valid:
                raise PermissionError
            with registry.database.transaction(scope) as tx:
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
