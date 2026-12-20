"""Only an explicit decision about an intact, server-issued display can enter C06."""
from datetime import datetime, timedelta
from typing import Literal
from uuid import uuid4

from cryptography.fernet import InvalidToken
from pydantic import Field

from contracts import core
from server.access import grants
from server.access.module import Id, Input
from server.delegation import plan
from server.delegation.intent import digest
from server.responses.choices import Invalid
from server.responses.current import Stale
from server.state import now


class Preview(Input):
    write_grant_id: Id


class Decision(Input):
    decision: Literal['approve', 'direct']
    displayed: dict
    proof: str = Field(min_length=1, max_length=512)
    responded_at: str


def rights(tx, card, generation):
    """K04 write consent inherits the connected calendar purpose. The H06
    projection is only for displaying this change to the owner in control.
    """
    write = grants.current(tx, generation, device=card['device_session'])
    grant = write['grant']
    change = card['change']
    fields = grants.FIELDS['write']
    if (tx.scope.owner_id != tx.scope.requester_id or change['account_id'] != tx.scope.account_id
            or write['source_ref'] != change['target'] or write['operation'] != 'write'
            or write['provider_scope'] != grants.SCOPES['write'] or write['data_type'] != 'calendar'
            or grant['purpose'] != card['grant']['purpose'] or grant['audience'] != tx.scope.agent_id
            or grant['destination'] != 'google' or grant['channel'] != 'oauth'
            or set(grant['allowed_fields']) != set(fields)):
        raise PermissionError
    if (change['action'] != 'calendar.change' or change['recipients'] != []
            or change['effects'] != ['일정 시간 변경'] or change['cost'] != {'unit': 'KRW', 'amount': 0}
            or any(set(change[side]) != {'start', 'end'} for side in ('before', 'after'))
            or card.get('questions')):
        raise Stale
    return dict(grant, purpose='change', audience=tx.scope.owner_id, channel='app',
                destination='control', allowed_fields=fields)


def terms(tx, card, generation, body=None, move=None):
    result = plan.envelope(card, {k: card[k] for k in ('proposal_id', 'proposal_revision', 'change', 'evidence')})
    result.update(scope='displayed_change', grant=rights(tx, card, generation))
    if body:
        result.update(task_id=body['task_id'], **{k: move[k] for k in (
            'step_id', 'operation_key', 'operation_revision', 'intent')})
    return result


def limit(tx, card, grant):
    session, = tx.connection.execute('SELECT expires_at FROM access_device WHERE device_id=%s',
                                     (card['device_session'],)).fetchone()
    return min(session, datetime.fromisoformat(card['valid_until']), datetime.fromisoformat(grant['valid_until']),
               *(datetime.fromisoformat(card['change'][side]['start']) for side in ('before', 'after')))


def preview(registry, tx, card, generation, body=None, move=None, prior=None):
    displayed = terms(tx, card, generation, body, move)
    deadline = limit(tx, card, displayed['grant'])
    instant = now()
    if instant >= deadline:
        raise Stale
    mode = 'approve' if body else 'direct'
    displayed.update(write_grant_id=generation, valid_until=deadline.isoformat(), decision=mode,
                     issued_at=instant.isoformat(), response_id=str(uuid4()), prior=prior)
    # Bind the actual bytes of every value (including JSON types). No opaque
    # proof alone suffices. The client must submit the complete display.
    proof = vault(registry).encrypt(digest('C06', displayed)).decode()
    return dict(displayed=displayed, proof=proof)


def vault(registry):
    if not registry.google.vault:
        raise PermissionError
    return registry.google.vault


def verify(registry, decision, mode):
    shown = decision.displayed
    try:
        signed = vault(registry).decrypt(decision.proof.encode())
        if signed != digest('C06', shown):
            raise Stale
        core.validate('Time', decision.responded_at)
        stamp = datetime.fromisoformat(decision.responded_at)
    except (InvalidToken, ValueError, OverflowError, RecursionError):
        raise Invalid from None
    if mode != decision.decision or mode != shown['decision']:
        raise Invalid
    if not (datetime.fromisoformat(shown['issued_at']) <= stamp <= now()
            < min(stamp + timedelta(minutes=10), datetime.fromisoformat(shown['valid_until']))):
        raise Stale
    return stamp
