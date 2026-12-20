from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.K05.fixture import BudgetCase, run


class Limits(BudgetCase):
    def test_refresh_races_a_refused_claim_before_its_commit(self):
        from dataclasses import replace
        from time import monotonic

        with self.project(), ThreadPoolExecutor(1) as workers:
            plan, decision = self.change()
            missed = self.cost.for_change(plan, decision, attempt_id='miss', bounded=True, simulated=True)
            current, claim = self.assignment(missed)
            check = self.call('funded', 1, purpose='verification')
            self.reserve(check)
            self.funds(7)  # Six uncommitted cents after the Verification hold.

            def refresh_and_retry():
                self.funds(20)
                retry = replace(missed, attempt_id='retry')
                try:
                    with self.db.transaction(self.scope) as tx:
                        self.assertTrue(self.cost.claim_change(tx, retry, *self.refs, claim=claim))
                        self.cost.dispatch(tx, retry, *self.refs, approval=decision)
                    return True
                except self.cost.Denied:
                    return False

            with self.db.transaction(self.scope) as tx:
                self.assertFalse(self.cost.claim_change(tx, missed, *self.refs, claim=claim))
                self.assertEqual(tx.history(missed.task_id, missed.step_id)[-1], current)
                future = workers.submit(refresh_and_retry)
                deadline = monotonic() + 5
                while not future.done() and monotonic() < deadline:
                    blockers, = tx.connection.execute('SELECT pg_blocking_pids(%s)',
                                                      (self.operator.info.backend_pid,)).fetchone()
                    if tx.connection.info.backend_pid in blockers:
                        break
                else:
                    self.fail('refresh did not wait for the refusing transaction')
            self.assertFalse(future.result(timeout=5), 'same approval dispatched before veto')
            with self.db.transaction(self.scope) as tx:
                self.assertEqual(tx.history(missed.task_id, missed.step_id)[-1], current)
                self.cost.dispatch(tx, check, *self.refs)
            report = self.read()
            self.assertEqual(report['model']['reserved_cents'], 1)
            self.assertEqual(report['service']['reserved_cents'], 0)
            self.assertEqual([step['step_id'] for step in report['affected_steps']], ['move'])

    def test_skipped_change_requires_fresh_consent_not_another_attempt(self):
        import os
        from datetime import timedelta
        from unittest.mock import patch
        from tests.K03.examples import NOW

        with self.project(), patch.dict(os.environ):
            plan, decision = self.change()

            def change(attempt, consent):
                return self.cost.for_change(plan, consent, attempt_id=attempt, bounded=True, simulated=True)

            self.funds(6)
            missed = change('missed', decision)
            _, claim = self.assignment(missed)
            with self.db.transaction(self.scope) as tx:
                self.assertFalse(self.cost.claim_change(tx, missed, *self.refs, claim=claim))
            self.funds(20)
            for key, old in [('retry', decision), ('parallel', dict(decision, approval_id='also-old'))]:
                with self.assertRaises(self.cost.Denied), self.db.transaction(self.scope) as tx:
                    self.cost.claim_change(tx, change(key, old), *self.refs, claim=claim)
            self.assertEqual(self.read()['service']['reserved_cents'], 0)
            later = (NOW + timedelta(seconds=1)).isoformat()
            os.environ['HEARTS_NOW'] = later
            fresh = dict(decision, approval_id='fresh', approved_at=later)
            call = change('new', fresh)
            with self.assertRaises(self.cost.Denied):
                self.reserve(call)
            with self.db.transaction(self.scope) as tx:
                self.assertTrue(self.cost.claim_change(tx, call, *self.refs, claim=claim))
            with self.db.transaction(self.scope) as tx:
                self.cost.dispatch(tx, call, *self.refs, approval=fresh)

    def test_withdrawal_survives_restart_restore_and_stale_credit(self):
        from psycopg import sql
        from server.bootstrap import discover
        from server.gates import restore
        from tests.K03.examples import STEP, schedule

        with self.project(2400):
            call = self.call('check', 20, purpose='verification')
            self.funds(20)
            with self.db.transaction(self.scope) as tx:
                self.cost.reserve(tx, call, *self.refs)
                schedule(tx)
            self.funds(None, owner_confirmed=False)
            # Restore the empty public snapshot preceding the hold and withdrawal.
            with restore(self.operator) as schema:
                tables = self.operator.execute('SELECT tablename FROM pg_tables WHERE schemaname = %s',
                                               (schema,)).fetchall()
                self.operator.execute(sql.SQL('TRUNCATE ') + sql.SQL(', ').join(
                    sql.Identifier(schema, name) for name, in tables))
            restarted = discover()
            restarted.database.dsn = self.db.dsn
            self.assertFalse(self.funds(20, evidence_revision=2))
            self.assertFalse(self.funds(20, evidence_revision=3))
            with restarted.database.transaction(self.scope) as tx:
                self.assertFalse(tx.history(*STEP))
                report = restarted.cost.allowance(tx, *self.refs)
                self.assertEqual(report['funding'], 'unknown')
                self.assertEqual(report['model']['reserved_cents'], 20)
            with self.assertRaises(self.cost.Denied), restarted.database.transaction(self.scope) as tx:
                restarted.cost.dispatch(tx, call, *self.refs)
            self.funds(20)
            with restarted.database.transaction(self.scope) as tx:
                restarted.cost.dispatch(tx, call, *self.refs)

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
            with self.assertRaises(PermissionError):
                self.read()
            with self.reconcile() as tx:
                self.cost.settle(tx, 'uncertain', None, *self.refs)
            self.assertEqual(self.read(other)['model']['reserved_cents'], 0)
            self.assertEqual(self.cost.summary(self.operator, user_days=1, completions=1)['reserved_cents'], 40)
            with self.assertRaises(self.cost.Denied), self.reconcile() as tx:
                self.cost.settle(tx, 'uncertain', 0, self.refs[0])
            with self.reconcile() as tx:
                self.cost.settle(tx, 'uncertain', 12, *self.refs)
            with self.assertRaises(self.cost.Denied), self.reconcile() as tx:
                self.cost.settle(tx, 'uncertain', 0, *self.refs)
            report = self.cost.summary(self.operator, user_days=1, completions=1)
            self.assertEqual((report['spent_cents']['model'], report['reserved_cents']), (12, 0))
            with self.assertRaises(PermissionError):
                self.read()
            with self.assertRaises(PermissionError):
                self.reserve(self.call('no-access', 1))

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
