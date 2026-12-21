"""Process an H04 once, under the same lock that revalidated its Proposal."""
from datetime import datetime
import json
from uuid import UUID
from zoneinfo import ZoneInfo

from contracts import core
from server.calendar.evidence.compare import fingerprint
from server.state import now

from .current import Stale
from .policy import blocked


class Invalid(Exception):
    pass


def previous(tx, card):
    return tx.connection.execute('''SELECT choice,scope
        FROM prevention.proposal_response WHERE proposal_id=%s AND revision=%s''',
        (UUID(card['proposal_id']), card['proposal_revision'])).fetchone()


def authorize(card, body):
    if (body['respondent_id'] != card['owner_id']
            or any(body[k] != card[k] for k in ('requester_id', 'owner_id', 'agent_id', 'roles', 'device_session'))
            or not core.same_terms('Grant', body['grant'], card['grant'])):
        raise PermissionError
    if body['proposal_id'] != card['proposal_id']:
        raise Stale
    if (len(body['response_id']) > 128 or not datetime.fromisoformat(card['grant']['valid_from'])
            <= datetime.fromisoformat(body['responded_at']) <= now()):
        raise Invalid
    choice = body['response']
    scopes = {'block_topic': {card['change']['action']}, 'accept': {'displayed_change', 'goal'}}
    if body['scope'] not in scopes.get(choice, {'displayed_change'}):
        raise Invalid
    for field, action in [('correction', 'edit'), ('wake_at', 'later'), ('confirmed', 'block_topic')]:
        if (field in body) != (choice == action):
            raise Invalid


def revise(registry, tx, card, correction, dependencies):
    change = card['change']
    if not correction.keys() <= {'start', 'end'}:
        raise Invalid
    times = {**change['after'], **correction}
    zone = ZoneInfo(change['time_zone'])
    try:
        start, end = (datetime.fromisoformat(times[k]) for k in ('start', 'end'))
        if not start.tzinfo or not end.tzinfo or end <= start:
            raise Invalid
        values = dict(start=start.astimezone(zone).isoformat(), end=end.astimezone(zone).isoformat())
    except (TypeError, ValueError, OverflowError):
        raise Invalid from None
    if values == change['after']:
        raise Invalid
    sealed = registry.google.vault.encrypt(json.dumps(values).encode())
    tx.connection.execute('''INSERT INTO proposal_edit (proposal_id,sources,grants,sealed)
        SELECT proposal_id,sources,%s,%s FROM calendar_intervention WHERE proposal_id=%s
        ON CONFLICT (owner_id,account_id,agent_id,proposal_id) DO UPDATE SET
           sources=excluded.sources,grants=excluded.grants,sealed=excluded.sealed''',
        (dependencies, sealed, UUID(card['proposal_id'])))
    tx.connection.execute('''UPDATE calendar_intervention SET proposal_revision=proposal_revision+1
        WHERE proposal_id=%s''', (UUID(card['proposal_id']),))


def bind_receipt(tx, response_key, signature):
    # A new response ID can acknowledge an already-applied choice. Bind that
    # ID too. A collision with another decision or hidden scope fails closed.
    if tx.connection.execute('''INSERT INTO prevention.response_receipt (response_key,signature)
            VALUES (%s,%s) ON CONFLICT DO NOTHING''', (response_key, signature)).rowcount:
        return True
    saved = tx.connection.execute('''SELECT signature FROM prevention.response_receipt
                                    WHERE response_key=%s''', (response_key,)).fetchone()
    if not saved or saved[0] != signature:
        raise Stale
    return False


def respond(registry, tx, card, body, dependencies):
    authorize(card, body)
    choice = body['response']
    # Ignore optional transport metadata. Only the validated H04 terms bind a retry.
    response_key = fingerprint(body['response_id'])
    terms = {k: body[k] for k in ('proposal_id', 'proposal_revision', 'response', 'responded_at',
             'scope', 'correction', 'confirmed', 'wake_at') if k in body}
    signature = fingerprint(json.dumps(terms, sort_keys=True))
    revision = card['proposal_revision']
    old = body['proposal_revision']
    if old != revision and not (choice == 'edit' and old + 1 == revision):
        raise Stale
    prior = previous(tx, body)
    fresh = bind_receipt(tx, response_key, signature)
    if prior:
        if prior == (choice, body['scope']) and (not fresh or choice in ('accept', 'approve')):
            return dict(response_id=body['response_id'], outcome='duplicate')
        raise Stale
    if not fresh or old != revision or blocked(tx):
        raise Stale
    wake = datetime.fromisoformat(body['wake_at']) if choice == 'later' else None
    if wake and wake <= now():
        raise Invalid
    key = UUID(card['proposal_id'])
    if not tx.connection.execute('''INSERT INTO prevention.proposal_response
        (proposal_id,revision,response_key,scope,responded_at,choice,recorded_at,wake_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
        (key, revision, response_key, body['scope'], datetime.fromisoformat(body['responded_at']),
         choice, now(), wake)).rowcount:
        raise Stale
    if wake:
        # Reuse the C03 wake and require a fresh generation. Even an unchanged
        # mismatch needs a new revision after the user's explicit deferral.
        tx.connection.execute("""UPDATE calendar_intervention SET decision='defer',reason='user',
                              wake_at=%s,material=NULL WHERE proposal_id=%s""", (wake, key))
    if choice == 'edit':
        revise(registry, tx, card, body['correction'], dependencies)
    # Mark withdrawals under lock. The outbox handles transport after commit.
    if choice == 'block_topic':
        tx.connection.execute('''UPDATE prevention.delivery SET withdrawn=true
            WHERE NOT withdrawn AND proposal_id IN (SELECT proposal_id::text FROM calendar_intervention)''')
    else:
        tx.connection.execute('''UPDATE prevention.delivery SET withdrawn=true
            WHERE proposal_id=%s AND revision=%s AND NOT withdrawn''', (str(key), revision))
    # An H04 accept/approve receipt grants no Task, H06 authority or external effect.
    return dict(response_id=body['response_id'], outcome='received')
