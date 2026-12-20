from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from contracts.core import session_credentials
from server import cost
from server.gates import Ref


def register(registry):
    registry.cost = cost
    router = APIRouter()

    @router.get('/v1/cost')
    def current(request: Request, response: Response, grant_id: str, agent_id: str, account_id: str | None = None):
        headers = request.headers
        credentials = session_credentials(headers.getlist('x-device-session'), headers.getlist('cookie'))
        authenticate = registry.policies.get('authenticated')
        try:
            if not authenticate or not grant_id.strip() or not credentials or not all(credentials):
                raise PermissionError
            with authenticate(credentials, account_id=account_id, agent_id=agent_id, grant_id=grant_id) as (tx, device):
                response.headers['Cache-Control'] = 'no-store'
                return cost.allowance(tx, Ref('session', device), Ref('revoke', grant_id))
        except PermissionError:
            return JSONResponse({'code': 'not_permitted'}, status_code=403)

    registry.routers.append(router)
