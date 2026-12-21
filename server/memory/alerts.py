"""D13 interview policy (#120). Feedback never authorizes a send or a calendar change."""
from datetime import datetime
import os

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from server.access import grants, sessions
from server.access.module import credentials
from server.responses.choices import previous
from server.responses.current import Stale, scoped, verified
from server.responses.module import ProposalRoute
from server.responses.policy import blocked
from server.state import now
from . import interview
from .feedback import alert_intent


class Feedback(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    proposal_revision: int = Field(gt=0)
    text: str = Field(max_length=1000)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    proposal_revision: int = Field(gt=0)
    confirmation_token: str = Field(min_length=43, max_length=43)
    accept: bool


LIMIT = ('회의 중에는 다음 확인 시점까지 답해야 하는 기한이 확인된 경우에만 알림을 보낼 수 있어요. '
         '그 외에는 회의가 끝나면 다시 확인해요. 알림 설정은 바뀌지 않았어요.')
MESSAGES = {
    'explain': '알림 설정은 바뀌지 않았어요.',
    'clarify': '앞으로 이 계정에서 회의 중에 면접 시간이 바뀌는 경우를 말씀하시나요? ' + LIMIT,
    'restricted': LIMIT,
    'unchanged': '기존 알림 설정을 유지했어요.',
    'unrecognized': '어떤 알림을 말씀하시는지 알려 주세요. 설정은 바뀌지 않았어요.',
}


def meeting_block(*, at: datetime, next_review: datetime, confirmed_deadline: datetime | None,
                  deferred: bool, quiet: bool, duplicate: bool, authorized: bool,
                  user_allows_urgent=False, device_allows_urgent=False):
    """D04 supplies current facts during a meeting. None only clears this veto.

    D04 owns scheduling, revalidation, caps, deduplication and delivery.
    No preference, assertion from the client or user message can confer urgency.
    The proposal-specific check may lift only the 'meeting' veto.
    """
    if not authorized or duplicate:
        return 'suppress'
    if confirmed_deadline is not None and confirmed_deadline <= at:
        return 'expired'
    if deferred:
        return 'deferred'
    if confirmed_deadline is None or confirmed_deadline > next_review:
        return 'meeting'
    if quiet and not (user_allows_urgent and device_allows_urgent):
        return 'quiet'
    return None


def _live(registry, tx, device, creds, key, revision):
    card, dependencies, result, records = verified(registry, tx, device, creds, key)
    if (card['proposal_revision'] != revision or blocked(tx) or previous(tx, card)
            or datetime.fromisoformat(card['valid_until']) <= now()):
        raise Stale
    return card, dependencies, result, records


def register(registry):
    # Offer the choice by default. Only a confirmed preference can lift the meeting veto.
    rollout = os.environ.get('HEARTS_INTERVIEW_ALERTS', '1') == '1'
    policy = 'interview_opt_in' if rollout else 'confirmed_deadline_only'
    router = APIRouter(route_class=ProposalRoute)
    feedback_path = '/v1/proposals/{proposal_id}/alert-feedback'
    settings_path = '/v1/accounts/{account_id}/agents/{agent_id}/interview-alerts'

    def opted_in(tx):
        return rollout and interview.enabled(tx.connection, registry.google.vault)

    def eligible(tx, result, records):
        return rollout and interview.matches(tx, registry.google.vault, result, records)

    def delivery_block(tx, device, creds, proposal_id, proposal_revision, **facts):
        # D04 uses the same scoped transaction as its final delivery decision.
        _, _, result, records = _live(registry, tx, device, creds, proposal_id, proposal_revision)
        reason = meeting_block(**facts)
        if reason == 'meeting' and eligible(tx, result, records):
            return 'quiet' if facts['quiet'] else None
        return reason

    registry.policies.update(meeting_alert_block=meeting_block, interview_exception=eligible,
                             interview_opted_in=opted_in, meeting_proposal_block=delivery_block)

    def status(tx, changed=False):
        saved = interview.enabled(tx.connection, registry.google.vault)
        return dict(account_id=tx.scope.account_id, agent_id=tx.scope.agent_id,
                    meeting_policy=policy, saved=saved, enabled=rollout and saved,
                    preference_changed=changed)

    def exchange(key, body, request):
        creds = credentials(request)
        with scoped(registry, creds, key) as (tx, device):
            card, deps, _, _ = _live(registry, tx, device, creds, key, body.proposal_revision)
            db = tx.connection
            binding = (tx.scope.owner_id, tx.scope.account_id, tx.scope.agent_id, device,
                       key, body.proposal_revision, deps)
            if isinstance(body, Confirmation):
                if not rollout:
                    raise Stale
                grant = grants.current(tx, deps[0], device=device)
                changed = interview.confirm(db, registry.google.vault, grant, binding,
                                            body.confirmation_token, body.accept)
                return status(tx, changed)

            action, explain = alert_intent(body.text)
            info = status(tx)
            extra = {}
            if rollout and action in ('confirm', 'clarify'):
                message = interview.QUESTION
                extra = interview.challenge(db, binding, datetime.fromisoformat(card['valid_until']))
            else:
                interview.cancel(db)
                if action == 'confirm' or body.text.strip().rstrip('.!') in ('네', '응', '맞아요', '맞아'):
                    action = 'unchanged' if rollout else 'restricted'
                message = MESSAGES[action]
            return dict(proposal_revision=body.proposal_revision, action=action, message=message,
                        explanation_requested=explain, **info, **extra)

    @router.post(feedback_path)
    def feedback(proposal_id: str, body: Feedback, request: Request):
        return exchange(proposal_id, body, request)

    @router.post(feedback_path + '/confirm')
    def confirm(proposal_id: str, body: Confirmation, request: Request):
        return exchange(proposal_id, body, request)

    @router.get(settings_path)
    @router.post(settings_path + '/disable')
    def settings(account_id: str, agent_id: str, request: Request):
        # Undo must remain available after the original proposal expires.
        with sessions.scoped(registry.database, credentials(request), account_id, agent_id) as (tx, _):
            if not tx.connection.execute('SELECT 1 FROM access_route').fetchone():
                raise PermissionError
            changed = request.method == 'POST' and interview.disable(tx.connection)
            return status(tx, changed)

    registry.routers.append(router)
