from unittest import TestCase

from tests.K08.fixture import assigned, run


class Refusals(TestCase):
    def test_callers_cannot_retarget_an_existing_environment_by_mutating_a_claim(self):
        from server.gates import Ref, stop

        first = assigned('first')
        assigned('second')
        first.registry.policies['sandbox'] = lambda tx, step, use: (Ref('session', 'web-1'),)
        with first.registry.database.transaction(first.scope) as tx:
            claim = tx.history('first', 'prepare')[-1]
            other = tx.history('second', 'prepare')[-1]
        job = first.registry.sandbox(first.scope, claim, 'worker')
        with first.registry.database.transaction(first.scope) as tx:
            stop(tx, 'first')
        claim.update(other)
        with self.assertRaises(PermissionError):
            job.run("print('second')")

    def test_deny_mismatched_and_inactive_work(self):
        from dataclasses import replace
        from server.gates import Ref, prevent, stop

        job = assigned('permission')
        for field in ('owner_id', 'account_id', 'agent_id', 'requester_id'):
            with self.subTest(field=field), self.assertRaises(PermissionError):
                replace(job, scope=job.scope._replace(**{field: 'different'})).run('print(1)')
        with self.assertRaises(PermissionError):
            replace(job, worker_id='stale').run('print(1)')
        with self.assertRaises(PermissionError), job.browser('https://unapproved.test', '<p>unsafe</p>'):
            self.fail('unauthorized page')
        with job.registry.database.transaction(job.scope) as tx:
            prevent(tx, Ref('revoke', 'permission'))
        with self.assertRaises(PermissionError):
            job.run('print(1)')
        live = assigned('stopped')
        with live.registry.database.transaction(live.scope) as tx:
            stop(tx, 'stopped')
        with self.assertRaises(PermissionError):
            live.run('print(1)')

    def test_approval_binds_the_program_not_just_the_interpreter(self):
        from hashlib import sha256
        from server.gates import Ref

        job = assigned('revision')
        permitted = 'print(6 * 7)'

        def authorize(tx, step, operation):
            if operation != ('python', sha256(permitted.encode()).hexdigest()):
                raise PermissionError('different revision')
            return (Ref('session', 'web-1'),)

        job.registry.policies['sandbox'] = authorize
        self.assertEqual(job.run(permitted), (0, '42\n'))
        with self.assertRaises(PermissionError):
            job.run('print(6 * 8)')

    def test_no_route_or_shared_files_and_no_worker_environment(self):
        import ipaddress
        import os
        from pathlib import Path

        address = ipaddress.IPv4Address(os.environ['CANARY'])
        self.assertTrue(address.is_private and not address.is_loopback and not address.is_link_local)
        marker = Path('/tmp/product-canary')
        marker.write_text('restricted')
        os.environ['SYNTHETIC_ACCESS'] = 'restricted'
        program = f'''
import errno, os, socket
from pathlib import Path
for port in (9201, 9202):
    with socket.socket() as connection:
        connection.settimeout(1)
        assert connection.connect_ex(('{address}', port)) == errno.ENETUNREACH
for path in ('/tmp/product-canary', '/app/server', '/app/contracts', '/run/hearts/execute', '/var/run/docker.sock'):
    assert not Path(path).exists()
assert not ({{'PGUSER', 'PGHOST', 'SYNTHETIC_ACCESS'}} & os.environ.keys())
assert os.getuid() != 0
print('isolated')
'''
        self.assertEqual(assigned('canaries').run(program), (0, 'isolated\n'))
        self.assertEqual(marker.read_text(), 'restricted')
        self.assertTrue(Path('/app/server').is_dir() and Path('/run/hearts/execute').is_socket())
        self.assertEqual(os.environ.pop('SYNTHETIC_ACCESS'), 'restricted')

    def test_failed_program_is_not_success(self):
        job = assigned('failed-program')
        self.assertEqual(job.run('print(12); raise SystemExit(7)'), (7, '12\n'))


class Drift(TestCase):
    def test_unexpected_environment_blocks_the_workload(self):
        with self.assertRaisesRegex(PermissionError, 'unsafe sandbox'):
            assigned('unexpected-environment').run('print(42)')


class ResourceBounds(TestCase):
    def test_refuse_oversized_reservations_before_execution(self):
        job = assigned('resource-caps')
        for limit in ('Memory', 'MemorySwap', 'NanoCpus', 'PidsLimit'):
            with self.subTest(limit=limit), self.assertRaisesRegex(PermissionError, 'unsafe sandbox'):
                job.run('print(42)')


class Cleanup(TestCase):
    def test_discard_even_if_destruction_fails(self):
        job = assigned('quarantine')
        with self.assertRaisesRegex(RuntimeError, 'cleanup failed'):
            job.run("from pathlib import Path; Path('/tmp/note').write_text('old')")
        self.assertEqual(job.run("from pathlib import Path; print(Path('/tmp/note').exists())"), (0, 'False\n'))


if __name__ == '__main__':
    run('negative')
