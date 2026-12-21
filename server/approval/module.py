"""The owner may approve an existing Task or give one exact direct instruction."""
from contextlib import contextmanager
from functools import partial

from fastapi import APIRouter, Request

from contracts import core
from server.access import sessions
from server.access.module import credentials
from server.control.store import authorized
from server.delegation import plan
from server.responses.choices import previous, respond
from server.responses.current import Stale, current, scoped
from server.responses.module import ProposalRoute
from server.responses.policy import blocked

from . import store
from .terms import Decision, Preview, preview, vault, verify


@contextmanager
def step_context(registry, request, task, step):
    creds = credentials(request)
    with authorized(registry, creds, task) as (_, device, scopes, select):
        if len(scopes) != 1:
            raise PermissionError
        tx = select(*scopes[0])
        yield tx, store.context(registry, tx, device, creds, task, step)


def direct(registry, creds, key, decision):
    stamp = verify(registry, decision, 'direct')
    shown = decision.displayed
    with scoped(registry, creds, key) as (tx, device):
        if key != shown['proposal_id'] or device != shown['device_session']:
            raise Stale
        # A lost reply is retrievable after a refresh, but an earlier H04
        # receipt on its own can never create an Action approval.
        saved = tx.connection.execute('''SELECT task_id FROM action_approval
            WHERE approval_id=%s AND decision='direct' ''', (shown['response_id'],)).fetchone()
        if saved:
            task, = saved
        else:
            card, dependencies = current(registry, tx, device, creds, key)
            if previous(tx, card) or card['proposal_revision'] != shown['proposal_revision']:
                raise Stale
            accept = plan.envelope(card, dict(handoff='H04', respondent_id=card['owner_id'],
                response_id=shown['response_id'], responded_at=decision.responded_at,
                proposal_id=key, proposal_revision=card['proposal_revision'],
                response='accept', scope='displayed_change'))
            core.validate('H04', accept)
            receipt = respond(registry, tx, card, accept, dependencies)
            task = registry.delegations['accept'](tx, card, dependencies, receipt['outcome'])
        ctx = store.context(registry, tx, device, creds, task, 'move')
        result = store.issue(tx, ctx, decision, stamp)
        sessions.recheck(tx, device, creds)
        return result


def register(registry):
    registry.policies['current_approval'] = partial(store.current, registry)
    router = APIRouter(route_class=ProposalRoute)
    approval = '/v1/tasks/{task_id}/steps/{step_id}/approval'
    instruction = '/v1/proposals/{proposal_id}/direct'

    @router.post(approval + '/preview')
    def show(task_id: str, step_id: str, request: Request, data: Preview):
        with step_context(registry, request, task_id, step_id) as (tx, ctx):
            body, card, move, _ = ctx
            return preview(registry, tx, card, data.write_grant_id, body, move, store.head(tx, move))

    @router.post(approval)
    def approve(task_id: str, step_id: str, request: Request, data: Decision):
        stamp = verify(registry, data, 'approve')
        with step_context(registry, request, task_id, step_id) as (tx, ctx):
            return store.issue(tx, ctx, data, stamp)

    @router.get(approval)
    def read(task_id: str, step_id: str, request: Request):
        with step_context(registry, request, task_id, step_id) as (tx, ctx):
            value = store.resolve(tx, ctx).approval
            # K01 binds the delivery envelope to the viewing device. Dispatch
            # still needs the active session of the original approver.
            return dict(value, device_session=ctx[0]['device_session'])

    @router.post(instruction + '/preview')
    def show_direct(proposal_id: str, request: Request, data: Preview):
        creds = credentials(request)
        with scoped(registry, creds, proposal_id) as (tx, device):
            vault(registry)
            card, _ = current(registry, tx, device, creds, proposal_id)
            if previous(tx, card) or blocked(tx):
                raise Stale
            return preview(registry, tx, card, data.write_grant_id)

    @router.post(instruction)
    def instruct(proposal_id: str, request: Request, data: Decision):
        return direct(registry, credentials(request), proposal_id, data)

    registry.routers.append(router)
