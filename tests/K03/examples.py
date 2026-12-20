import os
from datetime import datetime, timedelta

from contracts import handoffs
from server.state import Database, Scope
from tests.K09.wire import authority

NOW = datetime.fromisoformat(os.environ['HEARTS_NOW'])
SCOPE = Scope('demo-user', 'demo-user', 'demo-personal', 'career')
STEP = ('resume-a', 'read-state')
DATABASE = Database()


def envelope(purpose):
    return {'contract_version': '1.1.0', 'required_extensions': [], 'device_session': 'web-1',
            'grant': next(grant for grant in authority['grants'] if grant['purpose'] == purpose),
            **{name: authority[name] for name in ('requester_id', 'owner_id', 'agent_id', 'roles')}}


def schedule(tx, task_id=STEP[0], wake=NOW):
    plan = dict(envelope('change'), handoff='H05', task_id=task_id, goal='compare', limits=[], steps=[{
        'action': 'calendar.read', 'step_id': STEP[1], 'operation_key': 'recheck-a',
        'operation_revision': 1, 'intent': 'single_total', 'depends_on': [],
        'target': {'owner_id': SCOPE.owner_id, 'account_id': SCOPE.account_id,
                   'source_ref': 'fixture-source', 'source_revision': 5},
        'arguments': {'fields': ['start']}, 'expected_result': 'current_state',
        'preconditions': ['current_access'], 'destinations': ['control'],
        'cost': {'amount': 0, 'unit': 'KRW'}, 'side_effects': [],
    }])
    permitted = handoffs.receive('H05', plan, session='web-1', authority=authority, now=NOW)
    progress = dict(envelope('compare'), handoff='H07', task_id=permitted['task_id'],
                    step_id=permitted['steps'][0]['step_id'], operation_key=permitted['steps'][0]['operation_key'],
                    state_revision=1, assignment_revision=1, state='waiting', checkpoint='before-check',
                    control_holder=SCOPE.agent_id, wait_reason='due', next_check=wake.isoformat())
    tx.schedule(progress, handler='recheck')


def persisted():
    from server.bootstrap import discover

    registered = discover().database
    with registered.transaction(SCOPE) as tx:
        with tx.connection.transaction(force_rollback=True):
            schedule(tx, 'rolled-back')
        schedule(tx)
    with registered.transaction(SCOPE) as tx:
        schedule(tx)  # A duplicate initial delivery must not create another wake or trace.
        step, = tx.history(*STEP)
        assert (step['state_revision'], step['state'], step['next_check']) == (1, 'waiting', NOW.isoformat())
        assert step['operation_key'] == 'recheck-a' and 'attempt_id' not in step

        trace, = tx.traces(envelope('aggregate'))
        assert list(tx.traces(envelope('aggregate'), pending_only=True)) == [trace]
        assert trace['stage'] == 'execution' and trace['cost'] is None
        assert trace['started_at'] == NOW.isoformat()
        assert not {'task_id', 'checkpoint', 'operation_key', 'step_id'} & trace.keys()


def claim(worker, database=DATABASE):
    return database.claim(SCOPE, handler='recheck', worker_id=worker, lease=timedelta(minutes=1))


def advance(tx, step, worker):
    tx.advance(dict(envelope('compare'), **step, handoff='H07'), worker_id=worker)
