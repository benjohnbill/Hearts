"""K01 progress reads stay on the control process; no worker or provider call."""
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Header
from fastapi.responses import JSONResponse

from server.state import now

Session = Annotated[str | None, Header(alias='X-Device-Session')]
WebSession = Annotated[str | None, Cookie(alias='hearts_session')]


def register(registry):
    router = APIRouter(prefix='/v1/tasks/{task_id}/steps/{step_id}')

    def read(task_id, step_id, session, cookie, *, history):
        # The policy resolves current access from the session, not from stored progress.
        policy = registry.policies.get('progress')
        try:
            resolver = registry.policies.get('session')
            if resolver is None or policy is None:
                raise PermissionError
            device = None
            for credential in (session, cookie):
                if credential is None:
                    continue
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
    def current(task_id: str, step_id: str, session: Session = None, cookie: WebSession = None):
        return read(task_id, step_id, session, cookie, history=False)

    @router.get('/history')
    def progress_history(task_id: str, step_id: str, session: Session = None, cookie: WebSession = None):
        return read(task_id, step_id, session, cookie, history=True)

    registry.routers.append(router)
