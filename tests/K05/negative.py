from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.K05.fixture import BudgetCase, run


class Limits(BudgetCase):
    def test_recheck_full_commitment_and_unreconciled_credit_before_use(self):
        with self.project(2400):
            held = self.call('verification', 20, purpose='verification')
            self.reserve(held)
            self.funds(19)
            with self.assertRaises(self.cost.Denied), self.db.transaction(self.scope) as tx:
                self.cost.dispatch(tx, held, *self.refs)
            self.funds(20)
            with self.db.transaction(self.scope) as tx:
                self.cost.dispatch(tx, held, *self.refs)
            self.funds(5, deducted=12)
            with self.reconcile() as tx:
                self.cost.settle(tx, 'verification', 12, *self.refs)
            self.assertEqual(self.read()['funding'], 'unknown')
            self.funds(5, deducted=12)
            self.assertEqual(self.read()['service']['remaining_cents'], 5)
            self.reserve(self.call('service', 5, 'service', 'operation'))
            self.assertEqual(self.read()['model']['remaining_cents'], 0)

    def test_app_cannot_replenish_credit_or_release_uncertain_usage(self):
        import psycopg
        from server.gates import prevent

        with self.project():
            call = self.call('uncertain', 40)
            self.reserve(call)
            with self.db.transaction(self.scope) as tx:
                self.cost.dispatch(tx, call, *self.refs)
            for statement in ('UPDATE prevention.credit SET available = 9000',
                              'UPDATE prevention.cost_entry SET spent = 0',
                              'UPDATE prevention.cost_entry SET dispatched = false'):
                with self.subTest(statement=statement), self.assertRaises(psycopg.Error), self.db.transaction(self.scope) as tx:
                    tx.connection.execute(statement)
            with self.assertRaises(self.cost.Denied), self.reconcile() as tx:
                self.cost.settle(tx, 'uncertain', 41, *self.refs)
            other = self.scope._replace(owner_id='two', requester_id='two')
            with self.assertRaises(self.cost.Denied), self.reconcile(other) as tx:
                self.cost.settle(tx, 'uncertain', 0, *self.refs)
            with self.db.transaction(self.scope) as tx:
                prevent(tx, self.refs[1])
            with self.assertRaises(PermissionError), self.reconcile() as tx:
                self.cost.settle(tx, 'uncertain', 0, *self.refs)
            self.assertEqual(self.read(other)['model']['reserved_cents'], 0)
            self.assertEqual(self.cost.summary(self.operator, user_days=1, completions=1)['reserved_cents'], 40)

    def test_unknown_or_unsafe_credit_never_funds_a_call(self):
        from dataclasses import replace
        from server.state import now

        with self.project():
            for evidence in ({'available_cents': None}, {'deducted_cents': 1}, {'expires_at': now()},
                             {'expires_at': None}, {'owner_confirmed': False}, {'isolated': False},
                             {'spillover_blocked': False}, {'bedrock_eligible': False},
                             {'services_eligible': None}, {'available_cents': -1}, {'available_cents': True}):
                with self.subTest(evidence=evidence):
                    self.funds(300, **evidence)
                    self.assertEqual(self.read()['funding'], 'unknown')
                    with self.assertRaises(self.cost.Denied):
                        self.reserve(self.call('unknown', 1))
            self.funds(0)
            with self.assertRaises(self.cost.Denied):
                self.reserve(self.call('empty', 1))
            self.funds(300)
            for changes in ({'maximum_cents': None}, {'maximum_cents': True}, {'maximum_cents': -1},
                            {'maximum_cents': 0.5}, {'bounded': False}, {'simulated': False},
                            {'use_by': now()}, {'pool': 'cash'}, {'pool': 'shared', 'purpose': 'generation'}):
                with self.subTest(changes=changes), self.assertRaises(self.cost.Denied):
                    self.reserve(replace(self.call('unsafe', 1), **changes))
            self.assertEqual(self.read()['model']['reserved_cents'], 0)

    def test_all_owners_and_pools_compete_for_one_remaining_balance(self):
        with self.project(9000):
            self.reserve(self.call('prior', 50))
            with self.reconcile() as tx:
                self.cost.settle(tx, 'prior', 30, *self.refs)
            self.funds(10, deducted=30)
            owners = [self.scope.owner_id, 'two', 'three', 'four']
            barrier = Barrier(4)

            def compete(index):
                owner = owners[index]
                scope = self.scope._replace(owner_id=owner, requester_id=owner)
                pool = ['service', 'model', 'shared', 'model'][index]
                try:
                    with self.db.transaction(scope) as tx:
                        barrier.wait(timeout=5)
                        self.cost.reserve(tx, self.call('race', 10, pool, 'operation'), *self.refs)
                    return True
                except self.cost.Denied:
                    return False

            with ThreadPoolExecutor(4) as workers:
                self.assertCountEqual(workers.map(compete, range(4)), [True, False, False, False])
            for pool in ('model', 'service', 'shared'):
                self.assertEqual(self.read()[pool]['remaining_cents'], 0)
            with self.assertRaises(PermissionError):
                self.reserve(self.call('outsider', 1), self.scope._replace(owner_id='fifth'))

    def test_racing_accounts_share_one_owner_day_and_hold_unknown_cost(self):
        with self.project(2400):
            initial = self.call('initial', 15)
            self.reserve(initial)
            with self.reconcile() as tx:
                self.cost.settle(tx, initial.attempt_id, 12, *self.refs)
            barrier = Barrier(2)

            def compete(account):
                scope = self.scope._replace(account_id=account)
                try:
                    with self.db.transaction(scope) as tx:
                        barrier.wait(timeout=5)
                        self.cost.reserve(tx, self.call(account, 5), *self.refs)
                    return True
                except self.cost.Denied:
                    return False

            with ThreadPoolExecutor(2) as workers:
                self.assertCountEqual(workers.map(compete, ['first', 'second']), [True, False])
            last = self.call('equal', 3)
            self.reserve(last)
            with self.reconcile() as tx:
                self.cost.settle(tx, last.attempt_id, None, *self.refs)
            self.assertEqual(self.read()['model'], {'limit_cents': 20, 'spent_cents': 12,
                                                    'reserved_cents': 8, 'remaining_cents': 0,
                                                    'next_eligible_at': '2027-01-12T00:00:00+09:00'})
            with self.assertRaises(self.cost.Denied):
                self.reserve(self.call('over', 1))


if __name__ == '__main__':
    run('tests.K05.negative')
