"""Only trusted instruction resolvers call this API. IDs are never accepted from H04."""
from hashlib import sha256
import json

from server import gates
from server.responses.current import Stale


class Clarify(ValueError):
    """The requester must distinguish one total effect from another separate effect."""


def digest(*items):
    return sha256(json.dumps(items, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).digest()


def operation(tx, instruction, effect, material, *, intent, addition=None, replaces=None):
    """Resolve a stable instruction and effect slot, never a conversation, agent or Task ID.

    An explicitly additional effect needs its own authorized instruction ID.
    Retrying that instruction must still find its original operation.
    """
    if (not isinstance(instruction, str) or not instruction.strip() or not effect or not material
            or intent not in ('single_total', 'explicit_additional')
            or (intent == 'single_total' and addition is not None)
            or (intent == 'explicit_additional' and (not isinstance(addition, str) or not addition.strip()))):
        raise Clarify('한 번만 처리할까요, 별도로 한 번 더 처리할까요?')
    if tx.scope.requester_id != tx.scope.owner_id:
        raise PermissionError
    gates.require(tx)
    key = digest(instruction, effect, intent, addition)
    signature = digest(material)
    db = tx.connection
    if replaces is None:
        db.execute('''INSERT INTO prevention.intended_effect (instruction,material)
                      VALUES (%s,%s) ON CONFLICT DO NOTHING''', (key, signature))
    row = db.execute('''SELECT operation_key::text,operation_revision,material
        FROM prevention.intended_effect WHERE instruction=%s FOR UPDATE''', (key,)).fetchone()
    if not row:
        raise Stale
    identity, revision, previous = row
    if signature != previous:
        if type(replaces) is not int or replaces != revision:
            raise Stale
        revision, = db.execute('''UPDATE prevention.intended_effect
            SET operation_revision=operation_revision+1,material=%s WHERE instruction=%s
            RETURNING operation_revision''', (signature, key)).fetchone()
    return dict(operation_key=identity, operation_revision=revision, intent=intent)
