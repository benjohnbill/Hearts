from contextlib import contextmanager
from datetime import timedelta
from unittest import TestCase


def run(module):
    from tests.K03.fixture import cluster, compose
    with cluster():
        if module == 'tests.K05.positive':
            from tests.K10.upgrade import prior_database
            prior_database()
        compose('run', '--rm', '-T', 'migrate', 'python', '-m', 'unittest', '-v', module)


class BudgetCase(TestCase):
    @contextmanager
    def project(self, starting=9000):
        import psycopg
        from server.bootstrap import discover
        from server.gates import Ref
        from tests.K03.examples import NOW, SCOPE

        self.registry = discover()
        self.cost = self.registry.cost
        self.db = self.registry.database
        self.db.dsn = "dbname=budget options='-c role=hearts_app'"
        self.scope = SCOPE
        self.refs = (Ref('session', 'web-1'), Ref('revoke', 'access-v1'))
        with psycopg.connect(autocommit=True) as admin:
            admin.execute('CREATE DATABASE budget TEMPLATE hearts')
            try:
                with psycopg.connect('dbname=budget', autocommit=True) as operator:
                    self.operator = operator
                    from server.cost import initialize
                    initialize(operator, first_day=NOW.date(), owners=(SCOPE.owner_id, 'two', 'three', 'four'),
                               starting_cents=starting, simulated=True)
                    self.revision = 0
                    self.funds(starting)
                    yield
            finally:
                admin.execute('DROP DATABASE budget')

    def funds(self, available, *, deducted=0, **changes):
        from server.state import now
        self.revision += 1
        evidence = dict(evidence_revision=self.revision, available_cents=available, deducted_cents=deducted,
                        expires_at=now() + timedelta(days=31), owner_confirmed=True,
                        isolated=True, spillover_blocked=True, bedrock_eligible=True, services_eligible=True)
        return self.cost.refresh(self.operator, **(evidence | changes))

    def call(self, key, maximum, pool='model', purpose='generation'):
        from server.state import now
        return self.cost.Call(attempt_id=key, task_id='task', step_id=key, operation_key=key,
                              operation_revision=1, maximum_cents=maximum, pool=pool, purpose=purpose,
                              use_by=now() + timedelta(minutes=10), bounded=True, simulated=True)

    def change(self):
        import json
        from pathlib import Path
        from contracts import handoffs
        from server import gates
        from tests.K03.examples import NOW
        from tests.K09.wire import authority
        from tests.K10.attempts import approval

        plan = json.loads(Path('contracts/handoffs/accepted.json').read_text())['H05']
        maximum = {'amount': 7, 'unit': 'USD-cent'}
        plan['steps'][-1]['cost'] = maximum
        plan = handoffs.receive('H05', plan, session='web-1', authority=authority, now=NOW)
        with self.db.transaction(self.scope) as tx:
            decision = approval(tx, 'work-42', 'move-42')
            decision['change']['cost'] = maximum
            gates.bind(tx, 'work-42', 'move-42')
        return plan, decision

    def assignment(self, call):
        from tests.K03.examples import NOW, envelope

        progress = dict(envelope('compare'), handoff='H07', task_id=call.task_id, step_id=call.step_id,
                        operation_key=call.operation_key, state_revision=1, assignment_revision=1,
                        state='waiting', checkpoint='due', control_holder=self.scope.agent_id,
                        wait_reason='due', next_check=NOW.isoformat())
        with self.db.transaction(self.scope) as tx:
            tx.schedule(progress, handler='change')
        current = self.db.claim(self.scope, handler='change', worker_id='one', lease=timedelta(minutes=1))
        conditional = dict(progress, **current)
        conditional.update(state_revision=3, state='running', checkpoint='reserved', wait_reason=None)

        def claim(tx):
            tx.advance(conditional, worker_id='one')
            return True

        return current, claim

    def reconcile(self, scope=None):
        from server.bootstrap import discover
        db = discover().database
        db.dsn = "dbname=budget options='-c role=hearts_reconciler'"
        return db.transaction(scope or self.scope)

    def reserve(self, call, scope=None):
        with self.db.transaction(scope or self.scope) as tx:
            return self.cost.reserve(tx, call, *self.refs)

    def read(self, scope=None):
        with self.db.transaction(scope or self.scope) as tx:
            return self.cost.allowance(tx, *self.refs)
