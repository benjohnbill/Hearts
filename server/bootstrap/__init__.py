"""Hearts control and worker bootstrap."""
from collections.abc import Callable, Iterable
from datetime import timedelta
from importlib import import_module
from pathlib import Path
from typing import NamedTuple

from fastapi import APIRouter, FastAPI

import server
from server.state import Database, Scope


class Worker(NamedTuple):
    """Features resolve permitted scopes and recheck authority before acting on a claim."""
    scopes: Callable[[], Iterable[Scope]]
    run: Callable[[Scope, dict, str], None]
    lease: timedelta


class Registry:
    def __init__(self):
        self.database = Database()
        self.routers: list[APIRouter] = []
        self.workers: dict[str, Worker] = {}
        self.policies: dict[str, Callable] = {}
        self.push_transports = {}
        self.delegations: dict[str, Callable] = {}


def discover():
    registry = Registry()
    # The working directory and PYTHONPATH may name the same namespace root.
    for root in dict.fromkeys(Path(entry).resolve() for entry in server.__path__):
        for module in sorted(root.rglob('module.py')):
            path = module.relative_to(root).with_suffix('')
            import_module('server.' + '.'.join(path.parts)).register(registry)
    return registry


def application():
    registry = discover()
    app = FastAPI(title='Hearts')
    app.state.registry = registry
    for router in registry.routers:
        app.include_router(router)
    return app
