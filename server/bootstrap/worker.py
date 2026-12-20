"""Separate worker entry point. A callback never runs inside the claim transaction."""
import argparse
from time import sleep
from uuid import uuid4

from server.bootstrap import discover


def run_once(registry, worker_id):
    claimed = False
    for name, worker in registry.workers.items():
        for scope in worker.scopes():
            step = registry.database.claim(scope, handler=name, worker_id=worker_id, lease=worker.lease)
            if step is not None:
                claimed = True
                worker.run(scope, step, worker_id)
    return claimed


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    registry = discover()
    worker_id = str(uuid4())
    while True:
        active = run_once(registry, worker_id)
        if args.once:
            break
        if not active:
            sleep(1)
