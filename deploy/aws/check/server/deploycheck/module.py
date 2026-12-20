"""Synthetic feature for deployment checks only: two isolated users and a local handler.

No provider call, sign-in or product Stop. The image includes it, but only
check.*.yaml puts it on PYTHONPATH.
"""
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from server.bootstrap import Worker
from server.state import Database, Scope, TraceSink

SESSIONS = Path('/etc/hearts/check/sessions.json')
SCOPES = {name: Scope(name, name, 'check-account', 'check-agent') for name in ('check-a', 'check-b')}
HANDLER = 'deploy-check'
STEP = 'run'


def envelope(scope, purpose, device='check-control'):
    now = datetime.now(UTC)
    return {
        'contract_version': '1.1.0', 'required_extensions': [], 'device_session': device,
        'requester_id': scope.requester_id, 'owner_id': scope.owner_id, 'agent_id': scope.agent_id,
        'roles': ['owner'],
        'grant': {'consent_version': 1, 'purpose': purpose, 'audience': scope.owner_id, 'channel': 'app',
                  'allowed_fields': ['trace'] if purpose == 'aggregate' else ['start', 'end'],
                  'destination': 'control', 'valid_from': (now - timedelta(minutes=5)).isoformat(),
                  'valid_until': (now + timedelta(minutes=5)).isoformat()},
    }


def session(credential):
    """The file holds SHA-256 digests of random credentials, never the credentials."""
    device = json.loads(SESSIONS.read_text()).get(hashlib.sha256(credential.encode()).hexdigest())
    if device is None:
        raise PermissionError
    return device


def access(device, task_id, step_id):
    # Devices are named <user>.<client>, so web and phone of one user share tasks.
    scope = SCOPES.get(device.partition('.')[0])
    if scope is None:
        raise PermissionError
    return scope, envelope(scope, 'compare', device)


def complete(scope, step, worker_id):
    print(f"handler start {step['task_id']} assignment={step['assignment_revision']}", flush=True)
    if step['task_id'].startswith('slow-') and step['assignment_revision'] == 2:
        time.sleep(20)  # A window in which the check kills the first assignment.
    with Database().transaction(scope) as tx:
        tx.advance(dict(envelope(scope, 'compare'), **step, handoff='H07') | {
            'state_revision': step['state_revision'] + 1, 'state': 'succeeded', 'checkpoint': 'stored',
            'wait_reason': None, 'next_check': None}, worker_id=worker_id)
    print(f"handler done {step['task_id']}", flush=True)


def receive(wire):
    record = json.loads(wire)
    with Database().transaction(SCOPES[record['requester_id']]) as tx:
        tx.receive_trace(record)


def register(registry):
    registry.policies['session'] = session
    registry.policies['progress'] = access
    registry.workers[HANDLER] = Worker(lambda: SCOPES.values(), complete, timedelta(seconds=30))
    registry.database.trace_sink = TraceSink(SCOPES.values, lambda scope: envelope(scope, 'aggregate'), receive)
