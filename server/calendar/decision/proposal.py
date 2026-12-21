"""Build the private H03. The event supplies the duration, never the mail."""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from contracts.core import validate


def intervention(scope, device, request, grant, decision, reason, records=(), **fields):
    sources = [{k: r[k] for k in ('owner_id', 'account_id', 'source_ref', 'source_revision')}
               for r in records]
    record = dict(contract_version='1.2.0', required_extensions=[], handoff='H03',
                  requester_id=scope.requester_id, owner_id=scope.owner_id, roles=['owner'],
                  agent_id=scope.agent_id, device_session=device, grant=grant,
                  origin='discovery', opportunity_id=request.opportunity_id, evidence=sources,
                  decision=decision, reason=reason, **fields)
    validate('H03', record)
    return record


def proposal(event, result):
    """Only a single, private event can be moved without asking about recipients or scope."""
    values = event['values']
    if (values.get('attendees_complete') is not True or values.get('attendees') != []
            or 'recurrence' not in values or values['recurrence'] is not None):
        return None
    zone = ZoneInfo(values['time_zone'])
    current = result.current_start.astimezone(UTC)
    end = datetime.fromisoformat(values['end']).astimezone(UTC)
    start = result.announced_start.astimezone(UTC)
    duration = end - current
    if duration.total_seconds() <= 0:
        return None

    def interval(first, last):
        return dict(start=first.astimezone(zone).isoformat(), end=last.astimezone(zone).isoformat())

    change = dict(action='calendar.change', account_id=event['account_id'],
                  target=event['source_ref'], target_revision=result.target_revision,
                  before=interval(current, end), after=interval(start, start + duration),
                  time_zone=zone.key, recipients=[], cost=dict(amount=0, unit='KRW'),
                  effects=['일정 시간 변경'], reversible=True)
    minutes, seconds = divmod(duration.total_seconds(), 60)
    length = f'{int(minutes)}분' if not seconds else '소요 시간'
    reason = (f'공지와 캘린더의 시작 시각이 달라요. 공지에는 종료 시각이 없어 '
              f'기존 일정의 {length}을 유지하는 안을 제안해요.')
    return dict(change=change, reason=reason, missing_permissions=['calendar.write'],
                limits=['참석자 알림 없음', '아직 일정을 변경하지 않았어요.'], status='결정 대기')
