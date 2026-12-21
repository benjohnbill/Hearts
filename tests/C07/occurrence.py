"""Synthetic producer for an explicit notification decision.

C06 currently issues private decisions only. Seed a separate persisted
H05/H06 pair for the C07 consumer. Never convert a user's direct instruction.
"""
from datetime import UTC, timedelta
from unittest.mock import patch
from uuid import uuid4

from contracts import core
from server.access.directory import Recipient
from server.delegation import plan
from server.delegation.intent import digest, operation
from server.state import now
from tests.C02.fixture import EVENT, start
from tests.K04.fixture import route


def seed(registry, client, request, event, actual, notice, write, processing):
    guest = 'guest-1'
    registry.policies['resolve_recipient'] = lambda tx, key, channel: Recipient(
        guest, 'calendar', 'guest-calendar', now() - timedelta(days=1), now() + timedelta(days=1))
    share = client.call('/v1/access/grants', dict(route(event), operation='share',
        recipient=guest, destination='guest-calendar', purpose='compare', channel='calendar',
        fields=['start', 'end', 'time_zone'], valid_until='2027-01-11T13:40:00+09:00'))
    dependencies = [request.calendar, event['grant_id'], request.mail[0], processing]
    envelope = {k: actual[k] for k in ('contract_version', 'requester_id', 'owner_id', 'agent_id',
                                       'device_session', 'roles', 'grant')}
    envelope['required_extensions'] = []
    refs = [{k: item[k] for k in ('owner_id', 'account_id', 'source_ref', 'source_revision')}
            for item in (actual, notice)]
    change = dict(account_id=event['account_id'], target=EVENT, target_revision=actual['source_revision'],
                  before=dict(start=start(14), end=start(15)), after=dict(start=start(16), end=start(17)),
                  time_zone='Asia/Seoul', recipients=[guest], occurrence=actual['values']['recurrence'],
                  notification_grants={guest: share['grant_id']}, effects=['일정 시간 변경', '참석자 통지'],
                  reversible=True, action='calendar.change', cost=dict(amount=0, unit='KRW'))
    card = dict(envelope, proposal_id=str(uuid4()), proposal_revision=1, change=change, evidence=refs,
                limits=['한 회차만 변경'], missing_permissions=[], opportunity_id=request.opportunity_id)
    build = plan.build

    def approved_plan(tx, source, task):
        skeleton = build(tx, dict(source, change=dict(change, recipients=[])), task)
        effect = operation(tx, request.opportunity_id, ['calendar.change', EVENT], change,
                           intent='single_total', replaces=1)
        move = next(s for s in skeleton['steps'] if s['step_id'] == 'move')
        move.update(effect, side_effects=['time_change', 'notify_attendees'])
        skeleton['limits'] = ['one_occurrence', 'notify_exact_attendees']
        return skeleton

    with registry.policies['authenticated']((client.credential,), **route(event)) as (tx, device):
        with patch.object(plan, 'build', approved_plan):
            task = registry.delegations['accept'](tx, card, dependencies, 'received')
        key, revision = tx.connection.execute('''SELECT operation_key::text, operation_revision
            FROM prevention.intended_effect''').fetchone()
        identity = str(uuid4())
        stamp = now().astimezone(UTC)
        expiry = stamp + timedelta(minutes=10)
        value = dict(envelope, task_id=task, step_id='move', handoff='H06', operation_key=key,
                     operation_revision=revision, intent='single_total', approval_id=identity,
                     proposal_id=card['proposal_id'], proposal_revision=1, change=change, evidence=refs,
                     approved_at=stamp.isoformat(), expires_at=expiry.isoformat(), scope='displayed_change',
                     approver_id=tx.scope.owner_id, grant=dict(write['grant'], purpose='change',
                     audience=tx.scope.owner_id, channel='app', destination='control'))
        core.validate('H06', value)
        tx.connection.execute('INSERT INTO prevention.approval_head (operation_key,approval_id) VALUES (%s,%s)',
                              (key, identity))
        tx.connection.execute("""INSERT INTO action_approval (approval_id,task_id,step_id,device_id,
            write_grant_id,approved_at,expires_at,decision,request_digest,record_digest)
            VALUES (%s,%s,'move',%s,%s,%s,%s,'approve',%s,%s)""",
            (identity, task, device, write['grant_id'], stamp, expiry, digest('display', change), digest(value)))
        return value
