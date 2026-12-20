from functools import partial

from server.gates import available, confirm_non_application
from server.state import set_scope


def guarded_scope(connection, scope):
    set_scope(connection, scope)
    available(connection)


def register(registry):
    registry.database.set_scope = guarded_scope
    registry.confirm_non_application = partial(confirm_non_application, registry)
