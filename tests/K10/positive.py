from unittest import TestCase

if __name__ != '__main__':
    from tests.K10.attempts import approval


class Transactions(TestCase):
    def test_reassignment_needs_a_private_binding_but_keeps_the_veto(self):
        from server.bootstrap import discover
        from server.gates import bind, dispatch, stop
        from tests.K03.examples import SCOPE

        db = discover().database
        for field in ('agent_id', 'requester_id'):
            successor = SCOPE._replace(**{field: 'replacement'})
            task, operation = 'private-' + field, 'private-operation-' + field
            with db.transaction(SCOPE) as tx:
                bind(tx, task, operation)
            with self.assertRaises(PermissionError), db.transaction(successor) as tx:
                dispatch(tx, approval(tx, task, operation), 'not-assigned')
            with db.transaction(successor) as tx:
                self.assertFalse(tx.connection.execute(
                    'SELECT task_id FROM operation_gate WHERE operation_key = %s', (operation,)).fetchone())
                bind(tx, task, operation)
                bind(tx, 'independent-' + task, 'other-' + operation)
            with db.transaction(SCOPE) as tx:
                stop(tx, task)
            with self.assertRaises(PermissionError), db.transaction(successor) as tx:
                dispatch(tx, approval(tx, task, operation), 'after-stop')
            with db.transaction(successor) as tx:
                dispatch(tx, approval(tx, 'independent-' + task, 'other-' + operation), 'permitted')

    def test_dispatch_needs_committed_binding_and_blocks_across_reassignment(self):
        from server.bootstrap import discover
        from server.gates import bind, dispatch
        from tests.K03.examples import SCOPE, STEP, schedule

        db = discover().database
        task, operation = 'delegated', 'recheck-a'
        with db.transaction(SCOPE) as tx:
            with tx.connection.transaction(force_rollback=True):
                schedule(tx, task)
                bind(tx, task, operation)
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            dispatch(tx, approval(tx, task, operation), 'unbound')
        with db.transaction(SCOPE) as tx:
            self.assertFalse(tx.history(task, STEP[1]))
            schedule(tx, task)
            bind(tx, task, operation)
        with db.transaction(SCOPE) as tx:
            dispatch(tx, approval(tx, task, operation), 'original')
        successor = SCOPE._replace(agent_id='successor', requester_id='second')
        with db.transaction(successor) as tx:
            bind(tx, 'new-task', operation)
        with self.assertRaises(PermissionError), db.transaction(successor) as tx:
            dispatch(tx, approval(tx, 'new-task', operation, decision='different'), 'retry')
        other = successor._replace(owner_id='another-owner')
        with db.transaction(other) as tx:
            bind(tx, 'new-task', operation)
            dispatch(tx, approval(tx, 'new-task', operation), 'first')

    def test_session_lookup_and_offline_revocation(self):
        from server.bootstrap import discover
        from server.gates import Ref, prevent, require, session_lookup, session_digest
        from tests.K03.examples import SCOPE, STEP, schedule

        db = discover().database
        with db.transaction(SCOPE) as tx:
            schedule(tx, 'private')
        with session_lookup(db, 'opaque-digest') as lookup:
            self.assertEqual(lookup.execute("SELECT current_setting('hearts.session_digest')").fetchone(),
                             ('opaque-digest',))
            self.assertFalse(lookup.execute('SELECT 1 FROM step_state').fetchone())

        session = Ref('session', 'device-one')
        with db.transaction(SCOPE._replace(account_id=None)) as tx:
            prevent(tx, session)
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            require(tx, session)
            tx.history('private', STEP[1])
        with db.transaction(SCOPE) as tx:
            require(tx, Ref('session', 'device-two'))
            with session_digest(tx, 'latest-digest') as lookup:
                self.assertEqual(lookup.execute("SELECT current_setting('hearts.session_digest')").fetchone(),
                                 ('latest-digest',))
            self.assertFalse(tx.connection.execute("SELECT current_setting('hearts.session_digest')").fetchone()[0])
            self.assertTrue(tx.history('private', STEP[1]))

    def test_revocation_checked_with_the_read(self):
        from server.bootstrap import discover
        from server.gates import Ref, prevent, require
        from tests.K03.examples import SCOPE, STEP, schedule

        database = discover().database
        grant = Ref('revoke', 'calendar-read-v1')
        with database.transaction(SCOPE) as tx:
            require(tx, grant)
            schedule(tx)
        with database.transaction(SCOPE) as tx:
            prevent(tx, grant)
        with self.assertRaises(PermissionError), database.transaction(SCOPE) as tx:
            require(tx, grant)
            tx.history(*STEP)
        with database.transaction(SCOPE) as tx:
            require(tx, Ref('revoke', 'calendar-read-v2'))
            self.assertEqual(tx.history(*STEP)[0]['state'], 'waiting')


if __name__ == '__main__':
    from tests.K03.fixture import cluster, compose
    from tests.K10.upgrade import prior_database
    with cluster():
        prior_database()
        compose('run', '--rm', '-T', 'migrate', 'python', '-m', 'unittest', '-v',
                'tests.K10.upgrade', 'tests.K10.attempts.Terminal', 'tests.K10.delivery.Reassignment')
        compose('run', '--rm', '-T', 'api', 'python', '-m', 'unittest', '-v',
                'tests.K10.positive', 'tests.K10.delivery.Queue', 'tests.K10.delivery.Delivery',
                'tests.K10.attempts.Application')
