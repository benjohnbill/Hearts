from functools import partial

from server.sandbox.job import Job


def register(registry):
    registry.sandbox = partial(Job, registry)
