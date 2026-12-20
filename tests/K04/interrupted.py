"""An independent socket peer and a disposable worker. No provider content in diagnostics."""
import os
from contextlib import contextmanager
from datetime import timedelta
from multiprocessing import get_context
from socket import SO_RCVBUF, SO_SNDBUF, SOL_SOCKET, create_connection, socket
from unittest import TestCase
from unittest.mock import patch

from cryptography.fernet import Fernet

from server.access.transport import AccountTransport
from server.bootstrap import discover
from server.state import now
from tests.K04.fixture import fixture, route


def _worker(endpoint, key, values, prepared, read, size):
    registry = discover()
    registry.google.vault = Fernet(key)

    @contextmanager
    def connect(**scope):
        with create_connection(endpoint, timeout=5) as stream:
            stream.setsockopt(SOL_SOCKET, SO_SNDBUF, 1024)
            stream.setblocking(False)

            def receive(reader):
                reader.read(1)
                raise AssertionError('response should not arrive')

            def encode(credential, source, fields):
                command = f'GET /{source}?fields={fields[0]} HTTP/1.0\r\nAuthorization: Bearer {credential}\r\n'
                return command.encode().ljust(size - 4, b' ') + b'\r\n\r\n'

            yield AccountTransport(stream, encode, receive)

    connect.endpoints = {'headers': endpoint}
    registry.policies['account_transport'] = connect
    assert registry.policies['account_request'](values, pending=prepared, **read) is None


def interrupted_read():
    with fixture() as (registry, client), socket() as observer:
        key = Fernet.generate_key()
        registry.google.vault = Fernet(key)
        owner = client.login('interrupted')['owner_id']
        values = (client.credential,)
        mail = client.connect()['grants'][0]
        read = dict(route(mail), operation='headers', purpose='compare', channel='oauth', data_type='mail',
                    destination='google', recipient='career', source_ref='mail-2', fields=['headers.subject'],
                    aws_grant_id=client.aws(mail, ['headers.subject'])['grant_id'],
                    resource_fields={(owner, mail['account_id'], 'mail-2'): ['headers.subject']})
        observer.setsockopt(SOL_SOCKET, SO_RCVBUF, 1024)
        observer.settimeout(10)
        observer.bind(('127.0.0.1', 0))
        observer.listen()
        policies = registry.policies
        history = '/v1/access/history'
        for size in (65536, 256):
            prepared = policies['prepare_account_request'](values, **read)
            worker = get_context('spawn').Process(target=_worker, args=(observer.getsockname(), key, values,
                                                                       prepared, read, size))
            worker.start()
            try:
                peer, _ = observer.accept()
                with peer:
                    peer.settimeout(5)
                    observed = peer.recv(512)
                    assert observed.startswith(b'GET /mail-2?fields=headers.subject HTTP/1.0')
                    if size == 65536:
                        worker.join(5)
                        assert worker.exitcode == 0, 'partial write must not wait for the reply'
                        length = len(observed)
                        while part := peer.recv(4096):
                            length += len(part)
                        assert length < size
                        assert client.call(history)[-1]['outcome'] == 'unknown'
                    else:
                        assert client.call(history)[-1]['outcome'] == 'pending'
                        worker.kill()
                        worker.join(5)
                        assert worker.exitcode < 0
                        with patch.dict(os.environ, HEARTS_NOW=(now() + timedelta(minutes=1)).isoformat()):
                            assert client.call(history)[-1]['outcome'] == 'unknown', 'dead worker left pending'
            finally:
                if worker.is_alive():
                    worker.kill()
                    worker.join(5)
            with TestCase().assertRaises(PermissionError):
                policies['account_request'](values, **read, pending=prepared)
            assert not client.provider.arrivals
            observer.setblocking(False)
            with TestCase().assertRaises(BlockingIOError):
                observer.accept()
            observer.settimeout(10)
