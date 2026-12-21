from unittest import TestCase

if __name__ != '__main__':
    from tests.K10.attempts import approval


class Races(TestCase):
    def setUp(self):
        from server.bootstrap import discover
        from server.gates import bind
        from tests.K03.examples import SCOPE, NOW
        from tests.receiver.external_sink import ExternalSink

        self.db = discover().database
        self.scope = SCOPE
        self.next_scope = SCOPE._replace(agent_id='next', requester_id='requester')
        self.task = self._testMethodName
        self.operation = 'operation-' + self.task
        self.sink = self.enterContext(ExternalSink(NOW))
        self.sink.seed(SCOPE.account_id, 'item-1', 7, {})
        for assignee in (SCOPE, self.next_scope):
            with self.db.transaction(assignee) as tx:
                bind(tx, self.task, self.operation)
                bind(tx, self.task, 'later-' + self.operation)

    def wait_for_block(self, tx, pid, future):
        from time import monotonic

        deadline = monotonic() + 3
        while not future.done() and monotonic() < deadline:
            blockers, = tx.connection.execute('SELECT pg_blocking_pids(%s)', (pid,)).fetchone()
            if tx.connection.info.backend_pid in blockers:
                return
        self.fail('competing transaction did not wait for the expected scope')

    def wait_in_order(self, action):
        from concurrent.futures import ThreadPoolExecutor
        from queue import Queue
        from server.gates import cancel, require, stop

        started = Queue()

        def run():
            with self.db.transaction(self.next_scope) as tx:
                started.put(tx.connection.info.backend_pid)
                return action(tx)

        # Hold three independent blockers. Each commit reveals the next scope the
        # worker is waiting for, without relying on scheduling or elapsed delays.
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.db.transaction(self.scope) as operation:
                cancel(operation, self.operation)
                with self.db.transaction(self.scope) as task:
                    stop(task, self.task)
                    with self.db.transaction(self.scope) as account:
                        require(account)
                        future = pool.submit(run)
                        pid = started.get(timeout=5)
                        self.wait_for_block(account, pid, future)
                    self.wait_for_block(task, pid, future)
                self.wait_for_block(operation, pid, future)
            return future

    def test_dispatch_lock_order(self):
        pending = self.wait_in_order(self.send)
        with self.assertRaises(PermissionError):
            self.deliver(pending.result())
        self.assertEqual(self.sink.counts(), (0, 0, 0))

    def test_local_admission_lock_order(self):
        from server.gates import require_active

        pending = self.wait_in_order(lambda tx: require_active(tx, self.task, self.operation))
        with self.assertRaises(PermissionError):
            pending.result()

    def compete(self, first, second, *, second_scope=None):
        """Force genuine lock contention before the first transaction commits."""
        from concurrent.futures import ThreadPoolExecutor
        from queue import Queue

        started = Queue()

        def run():
            with self.db.transaction(second_scope or self.next_scope) as tx:
                started.put(tx.connection.info.backend_pid)
                return second(tx)

        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.db.transaction(self.scope) as tx:
                result = first(tx)
                future = pool.submit(run)
                self.wait_for_block(tx, started.get(timeout=5), future)
            return result, future

    def send(self, tx):
        from server.gates import dispatch
        from tests.K01.checks import delivery
        dispatch(tx, approval(tx, self.task, self.operation), 'attempt')
        return dict(delivery, account_id=self.scope.account_id, operation_key=self.operation,
                    attempt_id='attempt')

    def deliver(self, event):
        from tests.K01.checks import request
        self.assertEqual(request(self.sink.url, '/attempts', event)[0], 200)
        self.assertEqual(request(self.sink.url, '/changes', event)[0], 200)

    def test_local_admission_neither_binds_nor_spends_the_first_dispatch(self):
        from server.gates import bind, require_active

        self.operation = 'unbound-' + self.operation
        with self.db.transaction(self.scope) as tx:
            require_active(tx, self.task, self.operation)
        with self.assertRaises(PermissionError), self.db.transaction(self.scope) as tx:
            self.send(tx)
        self.assertEqual(self.sink.counts(), (0, 0, 0))

        with self.db.transaction(self.scope) as tx:
            bind(tx, self.task, self.operation)
        with self.db.transaction(self.scope) as tx:
            event = self.send(tx)
        self.deliver(event)
        self.assertEqual(self.sink.counts(), (1, 1, 1))

    def test_local_admission_serializes_with_each_veto(self):
        from server.gates import Ref, cancel, prevent, require_active, stop

        for kind in ('stop', 'cancel', 'revoke'):
            for first in ('veto', 'admit'):
                with self.subTest(kind=kind, first=first):
                    task = f'{self.task}-{kind}-{first}'
                    operation = 'op-' + task
                    grant = Ref('revoke', 'grant-' + task)

                    def admit(tx):
                        require_active(tx, task, operation, Ref('session', 'current'), grant)

                    def veto(tx):
                        if kind == 'stop':
                            stop(tx, task)
                        elif kind == 'cancel':
                            cancel(tx, operation)
                        else:
                            prevent(tx, grant)

                    if first == 'veto':
                        _, pending = self.compete(veto, admit)
                        with self.assertRaises(PermissionError):
                            pending.result()
                    else:
                        _, pending = self.compete(admit, veto)
                        pending.result()
                    with self.assertRaises(PermissionError), self.db.transaction(self.scope) as tx:
                        admit(tx)
                    with self.db.transaction(self.scope._replace(owner_id='separate')) as tx:
                        admit(tx)
                    with self.db.transaction(self.scope) as tx:
                        require_active(tx, task if kind != 'stop' else 'another-task',
                                       operation if kind != 'cancel' else 'another-operation',
                                       grant if kind != 'revoke' else Ref('revoke', 'another-grant'))

    def test_cancel_only_one_operation(self):
        from server.gates import cancel, dispatch

        _, result = self.compete(lambda tx: cancel(tx, self.operation), self.send)
        with self.assertRaises(PermissionError):
            self.deliver(result.result())
        with self.db.transaction(self.next_scope) as tx:
            dispatch(tx, approval(tx, self.task, 'later-' + self.operation), 'other')
        self.assertEqual(self.sink.counts(), (0, 0, 0))

    def test_session_withdrawal_serializes_before_authorization(self):
        from concurrent.futures import ThreadPoolExecutor
        from queue import Queue
        from server.gates import Ref, prevent, require

        initiator = Ref('session', 'current-device')
        revoked = Ref('session', 'offline-device')
        started = Queue()

        def read():
            with self.db.transaction(self.next_scope) as tx:
                started.put(tx.connection.info.backend_pid)
                require(tx, revoked)
                return tx.history(self.task, 'step')

        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.db.transaction(self.scope) as tx:
                require(tx, initiator, withdrawing_session=True)
                reader = pool.submit(read)
                self.wait_for_block(tx, started.get(timeout=5), reader)
                prevent(tx, revoked)
            with self.assertRaises(PermissionError):
                reader.result()
        with self.db.transaction(self.scope) as tx:
            require(tx, initiator)
        with self.assertRaises(PermissionError), self.db.transaction(self.scope) as tx:
            require(tx, initiator)
            prevent(tx, Ref('session', 'unscheduled-upgrade'))

    def test_rechecked_credential_stays_locked_through_use(self):
        from server.gates import Ref, prevent, require, session_digest

        ref = Ref('session', 'at-use')

        def recheck(tx):
            with session_digest(tx, 'credential-digest'):
                require(tx, ref)

        _, result = self.compete(recheck, lambda tx: prevent(tx, ref),
                                 second_scope=self.next_scope._replace(account_id=None))
        result.result()
        with self.assertRaises(PermissionError), self.db.transaction(self.scope) as tx:
            require(tx, ref)

    def test_revocation_protects_use_across_sessions_and_assignments(self):
        from server.gates import Ref, prevent, require

        for kind in ('session', 'revoke', 'delete', 'unshare'):
            ref = Ref(kind, self.task)
            scope = self.next_scope._replace(account_id=None) if kind == 'session' else self.next_scope
            _, result = self.compete(lambda tx: prevent(tx, ref), lambda tx: require(tx, ref), second_scope=scope)
            with self.assertRaises(PermissionError):
                result.result()

    def test_stop_first(self):
        from server.gates import stop
        _, result = self.compete(lambda tx: stop(tx, self.task), self.send)
        with self.assertRaises(PermissionError):
            self.deliver(result.result())
        self.assertEqual(self.sink.counts(), (0, 0, 0))

    def test_dispatch_first(self):
        from server.gates import dispatch, stop
        from tests.K03.examples import NOW

        event, result = self.compete(self.send, lambda tx: stop(tx, self.task))
        self.deliver(event)
        self.assertEqual(result.result(), NOW)
        for operation in (self.operation, 'later-' + self.operation):
            with self.assertRaises(PermissionError), self.db.transaction(self.scope) as tx:
                dispatch(tx, approval(tx, self.task, operation, decision='new'), 'another-attempt')
        self.assertEqual(self.sink.counts(), (1, 1, 1))
        self.assertEqual(self.sink.state(self.scope.account_id, 'item-1'), (8, {'marker': 'new'}))


class Storage(TestCase):
    """Only the migration process can interrupt the isolated store. Reads use hearts_app."""

    def setUp(self):
        import psycopg
        from server.bootstrap import discover

        self.admin = self.enterContext(psycopg.connect(autocommit=True))
        self.db = discover().database
        self.db.dsn = 'host=postgres user=hearts_app connect_timeout=2'

    def test_new_unprotected_table_fails_security_check(self):
        from tests.K10.security import check_schema

        check_schema(self.admin)
        with self.admin.transaction(force_rollback=True):
            self.admin.execute('CREATE TABLE new_source (id text)')
            with self.assertRaisesRegex(AssertionError, 'new_source'):
                check_schema(self.admin)

    def test_non_owner_cannot_bypass_or_forge_scope(self):
        import psycopg
        from server.gates import Ref, prevent, require
        from tests.K03.examples import SCOPE, STEP, schedule

        for account in (SCOPE.account_id, None):
            scope = SCOPE._replace(account_id=account)
            other = scope._replace(owner_id='separate')
            with self.db.transaction(scope) as tx:
                schedule(tx, 'scoped')
                prevent(tx, Ref('delete', 'deleted-ref'))
            with self.db.transaction(other) as tx:
                self.assertFalse(tx.history('scoped', STEP[1]))
                require(tx, Ref('delete', 'deleted-ref'))
                with self.assertRaises(psycopg.errors.InsufficientPrivilege), tx.connection.transaction():
                    tx.connection.execute('SET LOCAL row_security = off')
                    tx.history('scoped', STEP[1])
                with self.assertRaises(psycopg.errors.InsufficientPrivilege), tx.connection.transaction():
                    tx.connection.execute('''
                        INSERT INTO operation_gate (owner_id, task_id, operation_key)
                        VALUES (%s, 'foreign', 'forged')
                    ''', (scope.owner_id,))

    def test_logical_restore_keeps_current_prevention(self):
        from psycopg import sql
        from server.gates import Ref, bind, dispatch, prevent, require, restore, stop
        from tests.K03.examples import SCOPE, STEP, schedule

        with self.db.transaction(SCOPE) as tx:
            schedule(tx, 'original')
            for task in ('stopped', 'attempted', 'independent'):
                bind(tx, task, task)
        # Take an old logical copy of every restorable table, not the prevention schema.
        with restore(self.admin) as schema:
            tables = self.admin.execute('SELECT tablename FROM pg_tables WHERE schemaname = %s',
                                        (schema,)).fetchall()
            snapshot = {}
            for name, in tables:
                table = sql.Identifier(schema, name)
                with self.admin.cursor().copy(sql.SQL('COPY {} TO STDOUT').format(table)) as stream:
                    snapshot[name] = b''.join(stream)

        refs = [Ref(kind, 'restored') for kind in ('revoke', 'delete', 'unshare')]
        with self.db.transaction(SCOPE) as tx:
            schedule(tx, 'after-snapshot')
            for ref in refs:
                prevent(tx, ref)
            stop(tx, 'stopped')
            dispatch(tx, approval(tx, 'attempted', 'attempted'), 'first')
        with restore(self.admin) as schema:
            tables = [sql.Identifier(schema, name) for name in snapshot]
            self.admin.execute(sql.SQL('TRUNCATE ') + sql.SQL(', ').join(tables))
            for table, data in zip(tables, snapshot.values(), strict=True):
                with self.admin.cursor().copy(sql.SQL('COPY {} FROM STDIN').format(table)) as stream:
                    stream.write(data)

        with self.db.transaction(SCOPE) as tx:
            self.assertTrue(tx.history('original', STEP[1]))
            self.assertFalse(tx.history('after-snapshot', STEP[1]))
            require(tx, Ref('delete', 'independent'))
        for ref in refs:
            with self.assertRaises(PermissionError), self.db.transaction(SCOPE) as tx:
                require(tx, ref)
            with self.assertRaises(PermissionError), self.db.transaction(SCOPE) as tx:
                dispatch(tx, approval(tx, 'independent', 'independent'), 'dependent', ref)
        for task in ('stopped', 'attempted'):
            with self.assertRaises(PermissionError), self.db.transaction(SCOPE) as tx:
                dispatch(tx, approval(tx, task, task, decision='new'), 'after-restore')
        with self.db.transaction(SCOPE) as tx:
            dispatch(tx, approval(tx, 'independent', 'independent'), 'permitted')

    def test_failed_prevention_rolls_back_every_producer_change(self):
        import psycopg
        from server.gates import Ref, bind, dispatch, prevent, stop
        from tests.K03.examples import SCOPE, STEP, schedule

        with self.db.transaction(SCOPE) as tx:
            bind(tx, 'possible', 'operation')
        self.admin.execute('REVOKE INSERT ON prevention.record FROM hearts_app')
        try:
            for kind in ('delete', 'unshare', 'revoke', 'stop', 'possible'):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.db.transaction(SCOPE) as tx:
                    schedule(tx, kind)
                    if kind == 'stop':
                        stop(tx, kind)
                    elif kind == 'possible':
                        dispatch(tx, approval(tx, kind, 'operation'), 'attempt')
                    else:
                        prevent(tx, Ref(kind, 'dependency'))
                with self.db.transaction(SCOPE) as tx:
                    self.assertFalse(tx.history(kind, STEP[1]))
        finally:
            self.admin.execute('GRANT INSERT ON prevention.record TO hearts_app')

    def test_deny_without_current_store(self):
        from server.gates import require, require_active, restore, session_lookup
        from tests.K03.examples import SCOPE, STEP, schedule

        def closed():
            with self.assertRaises(PermissionError), self.db.transaction(SCOPE) as tx:
                tx.history(*STEP)
            with self.assertRaises(PermissionError), self.db.transaction(SCOPE) as tx:
                require_active(tx, 'local', 'check')
            with self.assertRaises(PermissionError), session_lookup(self.db, 'digest'):
                self.fail('pre-scope lookup released during outage')

        with self.db.transaction(SCOPE) as tx:
            require(tx)
            require_active(tx, 'local', 'check')
            schedule(tx, 'available')
        with restore(self.admin):
            closed()
        self.admin.execute('DELETE FROM prevention.store')
        try:
            closed()
        finally:
            self.admin.execute('INSERT INTO prevention.store VALUES (true)')
        self.admin.execute('ALTER TABLE prevention.record RENAME TO unavailable')
        try:
            closed()
        finally:
            self.admin.execute('ALTER TABLE prevention.unavailable RENAME TO record')
        with self.db.transaction(SCOPE) as tx:
            self.assertEqual(tx.history('available', STEP[1])[0]['state'], 'waiting')


if __name__ == '__main__':
    from tests.K03.fixture import cluster, compose
    with cluster():
        compose('run', '--rm', '-T', 'migrate', 'python', '-m', 'unittest', '-v', 'tests.K10.negative.Storage')
        compose('run', '--rm', '-T', 'api', 'python', '-m', 'unittest', '-v', 'tests.K10.negative.Races')
