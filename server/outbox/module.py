from server.outbox import Outbox


def register(registry):
    registry.outbox = Outbox(registry)
