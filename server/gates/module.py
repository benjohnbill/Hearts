from server.gates import available
from server.state import set_scope


def guarded_scope(connection, scope):
    set_scope(connection, scope)
    available(connection)


def register(registry):
    registry.database.set_scope = guarded_scope
