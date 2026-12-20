"""K01 Proposal endpoints. The client never chooses the connected account."""
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from jsonschema import ValidationError

from contracts import core
from server.access.module import credentials
from server.state import now

from .policy import UserCalendar, blocked
from .choices import Invalid, previous, respond
from .current import Missing, Stale, current, scoped


class ProposalRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def authorized(request):
            try:
                if request.method == 'POST':
                    origins = request.headers.getlist('origin')
                    if origins or 'cookie' in request.headers or 'x-device-session' not in request.headers:
                        if origins != [request.app.state.registry.google.origin()]:
                            raise PermissionError
                response = await handle(request)
            except PermissionError:
                response = JSONResponse({'code': 'not_permitted'}, status_code=403)
            except Missing:
                response = JSONResponse({'code': 'not_found'}, status_code=404)
            except Stale:
                response = JSONResponse({'code': 'stale_revision'}, status_code=409)
            except (Invalid, RequestValidationError, ValidationError):
                response = JSONResponse({'code': 'invalid_contract'}, status_code=422)
            response.headers['Cache-Control'] = 'no-store'
            return response
        return authorized


def register(registry):
    registry.policies['calendar_decision'] = UserCalendar(registry)
    router = APIRouter(prefix='/v1/proposals/{proposal_id}', route_class=ProposalRoute)

    def serve(request, key, body=None):
        creds = credentials(request)
        with scoped(registry, creds, key) as (tx, device):
            if body is not None:
                core.validate('H04', body)
            try:
                card, dependencies = current(registry, tx, device, creds, key)
            except Stale:
                # After a fresh read, only an existing delegation can establish
                # the same accepted revision. Never reopen the original card.
                retry = registry.delegations.get('accepted')
                if not retry or body is None or body['response'] != 'accept':
                    raise
                card, dependencies = retry(tx, device, creds, key, body['proposal_revision'])
            if body is None:
                if blocked(tx) or previous(tx, card):
                    raise Stale
                result = card
            else:
                result = respond(registry, tx, card, body, dependencies)
                delegate = registry.delegations.get('accept')
                if body['response'] == 'accept' and delegate:
                    # Bind the Task before the response transaction can commit.
                    result['task_id'] = delegate(tx, card, dependencies, result['outcome'])
                    core.validate('Id', result['task_id'])
                core.validate('Receipt', result)
            if datetime.fromisoformat(card['valid_until']) <= now():
                raise Stale
            return result

    @router.get('')
    def view(proposal_id: str, request: Request):
        return serve(request, proposal_id)

    @router.post('/responses')
    def submit(proposal_id: str, request: Request, body: dict):
        return serve(request, proposal_id, body)

    registry.routers.append(router)
