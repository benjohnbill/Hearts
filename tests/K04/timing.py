"""Expiry is a function of time, even when the withdrawal lock is held."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from select import select
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from server.state import now
from tests.K04.fixture import Client, fixture, route


def _read(client, owner, until):
    mail = client.connect()['grants'][0]
    fields = ['headers.subject']
    cloud = client.call('/v1/access/grants', dict(route(mail), operation='aws', recipient='hearts',
                        purpose='compare', fields=fields, channel='internal', valid_until=until.isoformat()))
    return dict(route(mail), operation='headers', purpose='compare', channel='oauth', data_type='mail',
                destination='google', recipient='career', source_ref='mail-2', fields=fields,
                aws_grant_id=cloud['grant_id'], resource_fields={(owner, mail['account_id'], 'mail-2'): fields})


def _expires(boundary):
    with fixture() as (registry, client), ThreadPoolExecutor(1) as pool:
        start = now()
        subject = 'expires-' + boundary
        token_expiry = start + timedelta(seconds=1 if boundary == 'device' else 7200)
        code = client.provider.code(client.start(), subject, exp=int(token_expiry.timestamp()))
        owner = client.call('/v1/access/complete', code)['owner_id']
        observer = Client(client.port, client.provider)
        watcher = client.provider.code(observer.start(), subject, exp=int(start.timestamp()) + 7200)
        observer.call('/v1/access/complete', watcher)
        # AWS grants must not outlive collection, so the collection control expires both at once.
        until = start + timedelta(seconds=1 if boundary == 'aws' else 3600)
        read = _read(client, owner, until)
        encoding, resume = Event(), Event()

        def paused():
            encoding.set()
            assert resume.wait(5)

        client.provider.at_start = paused
        expired = token_expiry if boundary == 'device' else until
        request = pool.submit(registry.policies['account_request'], (client.credential,), **read)
        assert encoding.wait(5)
        with patch.dict(os.environ, HEARTS_NOW=expired.isoformat()):
            resume.set()
            with TestCase().assertRaises(PermissionError):
                request.result(5)
            assert not client.provider.arrivals, 'read sent after ' + boundary + ' expired'
            assert observer.call('/v1/access/history')[-1]['outcome'] == 'blocked'


def device_expiry():
    _expires('device')


def aws_expiry():
    _expires('aws')


def collection_expiry():
    _expires('collection')


def total_deadline():
    with fixture() as (registry, client):
        owner = client.login('trickle')['owner_id']
        read = _read(client, owner, now() + timedelta(minutes=5))
        policies = registry.policies
        values = (client.credential,)
        prepared = policies['prepare_account_request'](values, **read)
        client.provider.response_timeout = 1
        disconnected = Event()

        def trickle(peer):
            # Supply a byte every quarter of the timeout. No individual read
            # can time out; only the total deadline can end this HTTP reply.
            peer.sendall(b'HTTP/1.0 200 OK\r\nContent-Length: 12\r\n\r\n')
            for byte in b'{"late":123}':
                if select([peer], [], [], .25)[0]:
                    assert peer.recv(1) == b''
                    disconnected.set()
                    return
                peer.sendall(bytes([byte]))

        client.provider.reply = trickle
        assert policies['account_request'](values, pending=prepared, **read) is None, 'late data released'
        assert disconnected.is_set(), 'reader continued receiving beyond its total deadline'
        assert client.call('/v1/access/history')[-1]['outcome'] == 'unknown'
        with TestCase().assertRaises(PermissionError):
            policies['account_request'](values, pending=prepared, **read)
        assert client.provider.arrivals == [('personal', 'mail-2', ('headers.subject',))]
