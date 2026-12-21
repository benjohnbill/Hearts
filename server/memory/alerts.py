"""D13, restricted policy (#120). Feedback never authorizes a send or a calendar change."""
from datetime import datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from server.access.module import credentials
from server.responses.choices import previous
from server.responses.current import Stale, current, scoped
from server.responses.module import ProposalRoute
from server.responses.policy import blocked
from server.state import now
from .feedback import alert_intent


class Feedback(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    proposal_revision: int = Field(gt=0)
    text: str = Field(max_length=1000)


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


def register(registry):
    registry.policies['meeting_alert_block'] = meeting_block
    router = APIRouter(prefix='/v1/proposals/{proposal_id}', route_class=ProposalRoute)

    @router.post('/alert-feedback')
    def feedback(proposal_id: str, body: Feedback, request: Request):
        creds = credentials(request)
        # Reuse the exact H03 reader, including the current evidence and account lock.
        with scoped(registry, creds, proposal_id) as (tx, device):
            card, _ = current(registry, tx, device, creds, proposal_id)
            if (card['proposal_revision'] != body.proposal_revision or blocked(tx)
                    or previous(tx, card) or datetime.fromisoformat(card['valid_until']) <= now()):
                raise Stale
            action, explain = alert_intent(body.text)
            if body.text.strip().rstrip('.!') in ('네', '응', '맞아요', '맞아'):
                # A bare answer in this surface cannot confirm a standing exception.
                action = 'restricted'
            # C16 owns the recorded reason. Never infer it from today's meeting.
            return dict(proposal_revision=body.proposal_revision, action=action, message=MESSAGES[action],
                        explanation_requested=explain, preference_changed=False,
                        meeting_policy='confirmed_deadline_only')

    registry.routers.append(router)
