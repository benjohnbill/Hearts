"""A pinned K02 route only. A live adapter needs separate conditional-write proof."""
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException, HTTPResponse
from io import BufferedReader
import json
import socket
from types import SimpleNamespace

from server.access.transport import ReplyStream

from server.google.read.records import Gap
from server.google.read.wire import OfflineTransport


def destination(registry):
    reader = registry.policies['google_read']
    reader._check_route()
    transport = reader.transport
    if type(transport) is not OfflineTransport:
        raise PermissionError
    return transport.endpoints['calendar']


def check_access(endpoint, account):
    # The synthetic provider exposes its independently effective access.
    # Never send a session or Google credentials on the replay connection.
    connection = HTTPConnection(*endpoint, timeout=4)
    try:
        connection.request('GET', '/context')
        with connection.getresponse() as reply:
            if reply.status != 200:
                raise Gap('unavailable')
            data = json.loads(reply.read(4096))
            if (not isinstance(data, dict) or data.get('account_id') != account
                    or data.get('scope') != 'calendar.write'):
                raise Gap('write_scope')
    except (OSError, HTTPException, ValueError):
        raise Gap('unavailable') from None
    finally:
        connection.close()


def encode(call, change, remote):
    # K02's expected_revision applies to one occurrence. Never replace a
    # series, overwrite attendees or fall back to an unconditional update.
    fields = dict(account_id=remote, target=change['target'], value=change['after'],
                  expected_revision=change['target_revision'], operation_key=call.operation_key,
                  attempt_id=call.attempt_id)
    payload = json.dumps(fields, allow_nan=False, separators=(',', ':')).encode()
    if len(payload) > 65536:
        raise Gap('request_limit')
    return payload


@contextmanager
def connect(endpoint, payload):
    """Connect before the final decision. A raw, single nonblocking send
    prevents implicit retries. HTTPResponse cannot follow a Location.
    """
    connection = HTTPConnection(*endpoint, timeout=5)
    try:
        connection.connect()
        stream = connection.sock
        if type(stream) is not socket.socket or stream.getpeername() != endpoint:
            raise PermissionError
        stream.setblocking(False)
        header = ('POST /changes HTTP/1.1\r\nHost: %s:%d\r\nContent-Type: application/json\r\n'
                  'Content-Length: %d\r\nConnection: close\r\n\r\n') % (*endpoint, len(payload))
        yield Write(stream, header.encode('ascii') + payload)
    finally:
        connection.close()


class Write:
    def __init__(self, stream, request):
        self.stream = stream
        self.request = request

    def send(self, endpoint):
        if not self.request or self.stream.getpeername() != endpoint or self.stream.getblocking():
            raise PermissionError
        request, self.request = self.request, None
        if self.stream.send(request) != len(request):
            raise ConnectionError

    def response(self):
        # Bound the entire response, even if data arrives one byte at a time.
        with BufferedReader(ReplyStream(self.stream, 5)) as reader:
            with HTTPResponse(SimpleNamespace(makefile=lambda mode: reader)) as reply:
                reply.begin()
                if reply.status == 412:
                    return 'precondition_failed'
                if 300 <= reply.status < 400:
                    return 'redirect_blocked'
                return 'received' if reply.status == 200 else 'unconfirmed'
