"""The trusted directory resolves IDs, not display labels, inside the caller's transaction."""
from datetime import datetime
from typing import NamedTuple

from server.state import now


class Recipient(NamedTuple):
    recipient_id: str
    channel: str
    destination: str
    valid_from: datetime
    valid_until: datetime


def require_recipient(registry, tx, recipient, channel, destination):
    resolve = registry.policies.get('resolve_recipient')
    if not resolve or not destination:
        raise PermissionError
    route = resolve(tx, recipient, channel)
    if (not isinstance(route, Recipient)
            or (route.recipient_id, route.channel, route.destination) != (recipient, channel, destination)
            or not all(isinstance(bound, datetime) and bound.tzinfo is not None
                       for bound in (route.valid_from, route.valid_until))
            or not route.valid_from <= now() < route.valid_until):
        raise PermissionError
