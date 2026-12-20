"""C01 owns the fixed verified destination and response parsing. K04 owns first write."""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from io import BufferedReader, RawIOBase
from ipaddress import ip_address
from socket import AF_INET, AF_INET6, SOCK_STREAM, socket
from ssl import CERT_REQUIRED, SSLSocket
from time import monotonic

from server.state import now


class ReplyStream(RawIOBase):
    """Every socket operation shares the original budget, including buffered parser reads."""

    def __init__(self, connection, timeout):
        self._connection = connection
        self._end = monotonic() + timeout
        self.deadline = now() + timedelta(seconds=timeout)

    def readable(self):
        return True

    def remaining(self):
        remaining = min(self._end - monotonic(), (self.deadline - now()).total_seconds())
        if remaining <= 0:
            raise TimeoutError
        return remaining

    def readinto(self, buffer):
        self._connection.settimeout(self.remaining())
        count = self._connection.recv_into(buffer)
        self.remaining()
        return count


@dataclass(frozen=True)
class AccountTransport:
    # A fresh, connected socket. Dial and TLS handshake finish before admission.
    connection: socket
    encode: Callable[[str, str, tuple[str, ...]], bytes]
    receive: Callable[[BufferedReader], tuple[str, object]]
    response_timeout: float = 10

    def verify(self, endpoint):
        stream = self.connection
        if (not 0 < self.response_timeout <= 60 or type(stream) not in (socket, SSLSocket)
                or stream.family not in (AF_INET, AF_INET6)
                or stream.type != SOCK_STREAM or stream.getblocking()):
            raise PermissionError
        host, port = stream.getpeername()[:2]
        if type(stream) is SSLSocket:
            if (not stream.server_hostname or (stream.server_hostname, port) != endpoint
                    or not stream.context.check_hostname or stream.context.verify_mode != CERT_REQUIRED
                    or not stream.getpeercert(binary_form=True)):
                raise PermissionError
        elif (host, port) != endpoint or not ip_address(host).is_loopback:
            raise PermissionError
