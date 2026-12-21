from contextlib import contextmanager
from uuid import uuid4

from tests.K04.fixture import fixture, route
from tests.K07.fixture import Scene


@contextmanager
def scene(*, admin=False):
    dsn = 'host=postgres user=hearts_app connect_timeout=2' if admin else ''
    with fixture(dsn) as (registry, client):
        client.login(str(uuid4()))
        s = Scene(registry, client)
        s.memory = lambda grant: s.api['memory'](s.credentials, **route(grant))
        yield s, s.memory(s.event)
