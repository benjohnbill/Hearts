from tests.K05.fixture import BudgetCase, run

if __name__ != '__main__':
    from tests.K05.http import Control


class Allowance(BudgetCase):
    def test_upgrade_keeps_prevention_and_does_not_imply_funding(self):
        import psycopg
        from server import gates
        from server.bootstrap import discover
        from server.migrations.index import migrate
        from tests.K03.examples import SCOPE
        from tests.K10.security import check_schema
        from tests.K10.upgrade import install_through

        registry = discover()
        registry.database.dsn = "dbname=prior options='-c role=hearts_app'"
        blocked = gates.Ref('revoke', 'older')
        with psycopg.connect() as source, psycopg.connect(dbname='prior', autocommit=True) as prior:
            with source.cursor().copy("""
                COPY (SELECT * FROM hearts_admin.migrations
                      WHERE name LIKE 'K03/%' OR name = 'K10/007_consumers.sql') TO STDOUT
            """) as rows, prior.cursor().copy('COPY hearts_admin.migrations FROM STDIN') as target:
                for row in rows:
                    target.write(row)
            install_through(prior, '011_suppression.sql')
            with registry.database.transaction(SCOPE) as tx:
                gates.prevent(tx, blocked)
            migrate(prior)
            migrate(prior)
            check_schema(prior)
            with self.assertRaises(PermissionError), registry.database.transaction(SCOPE) as tx:
                registry.cost.allowance(tx, blocked)
            with registry.database.transaction(SCOPE) as tx:
                report = registry.cost.allowance(tx, gates.Ref('revoke', 'current'))
                self.assertEqual(report['funding'], 'unknown')
                self.assertIsNone(report['model']['remaining_cents'])

    def test_four_people_thirty_days_no_borrowing_or_double_charging(self):
        import os
        from datetime import timedelta
        from unittest.mock import patch
        from tests.K03.examples import NOW

        with self.project(), patch.dict(os.environ):
            self.reserve(self.call('storage', 800, 'shared', 'operation'))
            for index in range(30):
                os.environ['HEARTS_NOW'] = (NOW + timedelta(days=index)).isoformat()
                for owner in (self.scope.owner_id, 'two', 'three', 'four'):
                    scope = self.scope._replace(owner_id=owner, requester_id=owner)
                    with self.reconcile(scope) as tx:
                        for pool, amount, purpose in [('model', 50, 'generation'), ('service', 10, 'operation')]:
                            call = self.call(f'{pool}-{index}', amount, pool, purpose)
                            self.cost.reserve(tx, call, *self.refs)
                            self.cost.dispatch(tx, call, *self.refs)
                            self.cost.settle(tx, call.attempt_id, amount, *self.refs)
            for pool in ('service', 'model', 'shared'):
                with self.assertRaises(self.cost.Denied):
                    self.reserve(self.call('above', 1, pool, 'operation'))
            report = self.cost.summary(self.operator, user_days=120, completions=0)
            self.assertEqual(report['spent_cents'], {'model': 6000, 'service': 1200, 'shared': 0})
            self.assertEqual(report['reserved_cents'], 800)
            self.assertEqual(report['cash_cents'], 0)
            self.assertEqual(report['per_user_day_cents'], 60)
            self.assertIsNone(report['per_completion_cents'])
            self.assertEqual(report['funding'], 'simulated')

    def test_at_midnight_keep_funded_verification_not_missed_work(self):
        import os
        from unittest.mock import patch
        from server import gates

        with self.project(2400), patch.dict(os.environ, HEARTS_NOW='2027-01-11T14:59:59+00:00'):
            funded = self.call('check', 20, purpose='verification')
            self.reserve(funded)
            missed = []
            for purpose in ('exploration', 'generation'):
                missed.append(self.call(purpose, 1, purpose=purpose))
                with self.db.transaction(self.scope) as tx:
                    with self.assertRaises(self.cost.Denied), tx.connection.transaction():
                        self.cost.reserve(tx, missed[-1], *self.refs)
                    self.cost.skip(tx, missed[-1], *self.refs)
            with self.db.transaction(self.scope) as tx:
                self.cost.dispatch(tx, funded, *self.refs)
                self.assertIsNotNone(gates.stop(tx, 'independent'))
            with self.assertRaises(self.cost.Denied), self.db.transaction(self.scope) as tx:
                self.cost.dispatch(tx, funded, *self.refs)
            report = self.read()
            self.assertCountEqual([s['step_id'] for s in report['affected_steps']], ['generation', 'exploration'])
            self.assertEqual(report['model']['next_eligible_at'], '2027-01-12T00:00:00+09:00')
            os.environ['HEARTS_NOW'] = '2027-01-11T15:00:00+00:00'
            self.assertEqual(self.read()['model']['remaining_cents'], 20)
            with self.assertRaises(self.cost.Denied):
                self.reserve(missed[0])
            self.reserve(self.call('new', 20))
            os.environ['HEARTS_NOW'] = '2027-02-09T15:00:00+00:00'
            with self.assertRaises(self.cost.Denied):
                self.reserve(self.call('day31', 1))
            self.assertIsNone(self.read()['model']['next_eligible_at'])

    def test_claim_and_cost_commit_together_before_one_dispatch(self):
        from datetime import timedelta
        from server import gates
        from tests.K03.examples import NOW, envelope

        with self.project():
            plan, decision = self.change()
            call = self.cost.for_change(plan, decision, attempt_id='exact', bounded=True, simulated=True)
            with self.assertRaises(self.cost.Denied):
                self.cost.for_change(plan, dict(decision, operation_revision=2), attempt_id='stale',
                                     bounded=True, simulated=True)
            step = call.task_id, call.step_id
            progress = dict(envelope('compare'), handoff='H07', task_id=call.task_id, step_id=call.step_id,
                            operation_key=call.operation_key, state_revision=1, assignment_revision=1,
                            state='waiting', checkpoint='due', control_holder=self.scope.agent_id,
                            wait_reason='due', next_check=NOW.isoformat())
            with self.db.transaction(self.scope) as tx:
                tx.schedule(progress, handler='change')
            claim = self.db.claim(self.scope, handler='change', worker_id='one', lease=timedelta(minutes=1))
            conditional = dict(progress, **claim)
            conditional.update(state_revision=3, state='running', checkpoint='reserved', wait_reason=None)
            with self.assertRaises(PermissionError), self.db.transaction(self.scope) as tx:
                tx.advance(conditional, worker_id='one')
                self.cost.reserve(tx, call, *self.refs)
                self.assertEqual(tx.history(*step)[-1]['operation_key'], call.operation_key)
                gates.prevent(tx, self.refs[1])
                self.cost.dispatch(tx, call, *self.refs, approval=decision)
            self.assertEqual(self.read()['service']['reserved_cents'], 0)
            with self.db.transaction(self.scope) as tx:
                self.assertEqual(tx.history(*step)[-1], claim)
                tx.advance(conditional, worker_id='one')
                self.cost.reserve(tx, call, *self.refs)
            with self.db.transaction(self.scope) as tx:
                latest = tx.history(*step)[-1]
                self.assertEqual((latest['operation_key'], latest['checkpoint']), ('move-42', 'reserved'))
                self.assertEqual(self.cost.allowance(tx, *self.refs)['service']['reserved_cents'], 7)
            with self.assertRaises(self.cost.Denied), self.db.transaction(self.scope) as tx:
                changed = dict(decision, change=dict(decision['change'], cost={'amount': 8, 'unit': 'USD-cent'}))
                self.cost.dispatch(tx, call, *self.refs, approval=changed)
            with self.db.transaction(self.scope) as tx:
                self.cost.dispatch(tx, call, *self.refs, approval=decision)
            with self.assertRaises(PermissionError), self.db.transaction(self.scope) as tx:
                gates.dispatch(tx, decision, 'second')
            self.assertEqual(self.read()['service']['reserved_cents'], 7)

    def test_starting_credit_sets_whole_daily_cents_not_cash(self):
        for starting, expected in ((2400, 20), (2519, 20), (6000, 50), (9000, 50)):
            with self.subTest(starting=starting), self.project(starting):
                report = self.read()
                self.assertEqual(report['funding'], 'simulated')
                self.assertEqual(report['cash_cents'], 0)
                self.assertEqual(report['model']['remaining_cents'], expected)
                self.assertEqual(report['service']['remaining_cents'], 10)
                self.assertEqual(report['shared']['remaining_cents'], 800)


if __name__ == '__main__':
    run('tests.K05.positive')
