"""A validated H05 describes intended work, never authority to dispatch it."""
from datetime import datetime, timedelta
from uuid import uuid4

from contracts import core, handoffs
from server import gates
from server.access import sessions
from server.responses.current import Stale
from server.state import now

from .intent import digest, operation


def build(tx, card, task):
    change = card['change']
    target, = [ref for ref in card['evidence'] if ref['source_ref'] == change['target']]
    if (target['account_id'] != tx.scope.account_id or target['owner_id'] != tx.scope.owner_id
            or target['source_revision'] != change['target_revision'] or change['action'] != 'calendar.change'
            or change['recipients'] or change['cost']['amount'] != 0):
        raise PermissionError
    effect = operation(tx, card['opportunity_id'], [change['action'], change['target']],
                       change, intent='single_total')
    common = dict(target=target, destinations=['control'], cost=change['cost'])

    def read(name, fields, expected, dependencies=()):
        return dict(common, action='calendar.read', step_id=name, operation_key=str(uuid4()),
                    operation_revision=1, intent='single_total', depends_on=list(dependencies),
                    arguments=dict(fields=fields), preconditions=['current_access'],
                    expected_result=expected, side_effects=[])

    steps = [
        read('check', ['start', 'end', 'time_zone'], 'current_interval'),
        read('scope', ['attendees', 'attendees_complete', 'recurrence'], 'private_occurrence'),
        dict(common, **effect, step_id='move', action='calendar.change', depends_on=['check', 'scope'],
             arguments=change['after'], expected_result='updated_state', side_effects=['time_change'],
             preconditions=['current_access', 'calendar.write', 'current_approval']),
        read('verify', ['start', 'end', 'time_zone'], 'matching_interval', ['move']),
    ]
    plan = dict(handoff='H05', task_id=task, goal='move_occurrence',
                limits=['no_attendee_notifications'], steps=steps)
    validate(envelope(card, plan))
    return plan


def envelope(card, plan):
    terms = {k: card[k] for k in ('contract_version', 'required_extensions', 'requester_id',
             'owner_id', 'agent_id', 'roles', 'device_session', 'grant')}
    return dict(terms, **plan)


def validate(plan):
    handoffs.validate('H05', plan)
    operations = set()
    for step in plan['steps']:
        fields = step['arguments'].get('fields', step['arguments'])
        if (step['operation_key'] in operations or step['target']['owner_id'] != plan['owner_id']
                or not set(fields) <= set(plan['grant']['allowed_fields'])
                or step['destinations'] != ['control']):
            raise PermissionError
        operations.add(step['operation_key'])


def current_effect(tx, plan, card):
    """Compare the sealed plan against the owner-wide current revision and Task binding."""
    validate(plan)
    tx._check(plan)
    tx._check(card)
    move, = [s for s in plan['steps'] if s['action'] == 'calendar.change']
    change = card['change']
    expected = digest(card['opportunity_id'], [change['action'], change['target']], 'single_total', None)
    gates.require_active(tx, plan['task_id'], move['operation_key'])
    head = tx.connection.execute('''SELECT e.operation_key::text,e.operation_revision,e.material
        FROM prevention.intended_effect e JOIN operation_gate g
          ON e.operation_key::text=g.operation_key
        WHERE e.instruction=%s AND g.task_id=%s FOR UPDATE OF e''', (expected, plan['task_id'])).fetchone()
    if (head != (move['operation_key'], move['operation_revision'], digest(change))
            or move['intent'] != 'single_total' or change['account_id'] != tx.scope.account_id
            or move['target'] not in card['evidence'] or move['target']['source_ref'] != change['target']
            or move['target']['source_revision'] != change['target_revision']
            or move['arguments'] != change['after'] or move['cost'] != change['cost']):
        raise Stale
    return move


def check_approval(tx, plan, card, approval):
    """C06 must also establish approval provenance. This comparison never grants permission."""
    core.validate('H06', approval)
    move = current_effect(tx, plan, card)
    gates.require(tx, gates.Ref('session', approval['device_session']))
    sessions.active(tx, approval['device_session'])
    approved = datetime.fromisoformat(approval['approved_at'])
    limit = min(approved + timedelta(minutes=10), datetime.fromisoformat(approval['expires_at']),
                datetime.fromisoformat(approval['grant']['valid_until']),
                datetime.fromisoformat(card['valid_until']))
    if (not datetime.fromisoformat(approval['grant']['valid_from']) <= approved <= now() < limit
            or approval['scope'] != 'displayed_change' or approval['task_id'] != plan['task_id']
            or approval['grant']['purpose'] != 'change'
            or approval['approver_id'] != card['owner_id']
            or any(approval.get(k) != card[k] for k in ('requester_id', 'owner_id', 'agent_id',
                    'proposal_id', 'proposal_revision', 'evidence'))
            or any(approval[k] != move[k] for k in ('step_id', 'operation_key', 'operation_revision', 'intent'))
            or not core.same_terms('Change', approval['change'], card['change'])):
        raise Stale


def ready(plan, states, *, unavailable=()):
    """A blocked dependency holds only its descendants. Never release effects here."""
    validate(plan)
    return [s['step_id'] for s in plan['steps'] if s['action'] == 'calendar.read'
            and s['step_id'] not in unavailable and states.get(s['step_id']) == 'waiting'
            and all(states.get(key) == 'succeeded' for key in s['depends_on'])]
