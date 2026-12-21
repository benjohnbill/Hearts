"""Interleave real K10 transactions at the trusted worker's local transport boundary."""
import os
import socket
from contextlib import nullcontext
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from psycopg.errors import UniqueViolation

from server.gates import Ref, prevent, stop
from tests.K03.examples import NOW
from tests.K08.fixture import assigned

# A second observer reads the disposable file directly via Docker before destruction.
ORDERS = [('stop', False), ('stop', True), ('revoke', False), ('revoke', True),
          ('expiry', False), ('failed-commit', False)]
DOCUMENT = '<a id="marker" download="marker.txt" href="data:text/plain,admitted">Save</a>'
PROGRAM = '''from pathlib import Path
path = Path('/tmp/downloads/marker.txt')
path.parent.mkdir(exist_ok=True)
path.write_text('admitted')
'''


class Admission(TestCase):
    def test_program(self):
        self.exercise(False)

    def test_browser(self):
        self.exercise(True)

    def exercise(self, browser):
        for cause, admitted in ORDERS:
            with self.subTest(cause=cause, admitted=admitted), patch.dict(os.environ):
                task = f'{browser}-{cause}-{admitted}'
                job = assigned(task)
                registry = job.registry
                interrupted = False
                write = socket.SocketIO.write

                def interrupt(stream, data):
                    nonlocal interrupted
                    # Pause on first transport after initial checks, or immediately
                    # before the admitted payload is released. Never replace a write.
                    if not interrupted and (not admitted or b'marker' in bytes(data)):
                        interrupted = True
                        if cause == 'expiry':
                            os.environ['HEARTS_NOW'] = (NOW + timedelta(minutes=3)).isoformat()
                        elif cause == 'failed-commit':
                            authorize = registry.policies['sandbox']

                            def defer_error(tx, step, use):
                                tx.connection.execute('''CREATE TEMP TABLE conflict (
                                    id int UNIQUE DEFERRABLE INITIALLY DEFERRED) ON COMMIT DROP''')
                                tx.connection.execute('INSERT INTO conflict VALUES (1), (1)')
                                return authorize(tx, step, use)

                            registry.policies['sandbox'] = defer_error
                        else:
                            with registry.database.transaction(job.scope) as tx:
                                tx.connection.execute("SET LOCAL lock_timeout = '2s'")
                                if cause == 'stop':
                                    stop(tx, task)
                                else:
                                    prevent(tx, Ref('revoke', task))
                    return write(stream, data)

                context = job.browser('https://apply.test', DOCUMENT) if browser else nullcontext()
                with context as page:
                    with patch.object(socket.SocketIO, 'write', interrupt):
                        with self.assertRaises(UniqueViolation if cause == 'failed-commit' else PermissionError):
                            if browser:
                                page.download('#marker')
                            else:
                                job.run(PROGRAM)
                    self.assertTrue(interrupted)
                    if admitted:
                        with self.assertRaises(PermissionError):
                            if browser:
                                page.text('a')
                            else:
                                job.run(PROGRAM)
