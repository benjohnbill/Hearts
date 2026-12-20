"""Independent H10 publisher. Receivers deduplicate retries by the stored attempt ID."""
import argparse
import logging
from http.client import HTTPException
from time import sleep

from contracts import handoffs
from server.bootstrap import discover


def publish_once(registry):
    database = registry.database
    sink = database.trace_sink
    if sink is None:
        return
    for scope in sink.scopes():
        acknowledged = []
        try:
            envelope = sink.envelope(scope)
            with database.transaction(scope) as tx:
                batch = list(tx.traces(envelope, pending_only=True, limit=64))
            for record in batch:
                sink.receive(handoffs.encode('H10', record))
                acknowledged.append(record['trace_id'])
        except (OSError, HTTPException):
            logging.warning('H10 delivery gap')
        # A crash before acknowledgement leaves the same opaque IDs pending, never a worker wake.
        if acknowledged:
            with database.transaction(scope) as tx:
                tx.connection.execute('''
                    UPDATE step_state SET trace_pending = false
                    WHERE trace_pending AND trace->>'trace_id' = ANY(%s)
                ''', (acknowledged,))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    registry = discover()
    while True:
        publish_once(registry)
        if args.once:
            break
        sleep(1)
