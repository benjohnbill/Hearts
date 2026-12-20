"""Witness the outbound hop to the fixed Compose provider, for any HTTP client."""
import socket
from contextlib import ExitStack, closing, contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.forward(None)

    def do_POST(self):
        self.connection.settimeout(5)
        # Pass the bytes through. Only the provider and K01 validate a change.
        try:
            size = int(self.headers.get('Content-Length', '0'))
            data = self.rfile.read(size) if 0 < size <= 65536 else b''
        except (ValueError, TimeoutError):
            data = b''
        self.forward(data)

    def forward(self, data):
        server = self.server
        try:
            with ExitStack() as stack:
                destination = server.destination
                if self.command == 'POST' and self.path == '/changes':
                    with server.lock:
                        server.sent += 1
                        disconnect, server.disconnect = server.disconnect, False
                    if disconnect:
                        # Reserve a port without listening: the same send path gets a real refusal.
                        unavailable = stack.enter_context(socket.socket())
                        unavailable.bind(('127.0.0.1', 0))
                        destination = '127.0.0.1:' + str(unavailable.getsockname()[1])
                provider = stack.enter_context(closing(HTTPConnection(destination, timeout=5)))
                provider.request(self.command, self.path, data, {'Content-Type': 'application/json'})
                with provider.getresponse() as reply:
                    body = reply.read()
                    self.send_response(reply.status)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
        except ConnectionError:
            # Preserve response loss; do not synthesize a provider result.
            self.close_connection = True


@contextmanager
def transport(destination):
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        server.destination = destination
        server.lock = Lock()
        server.sent = 0
        server.disconnect = False
        server.thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        server.thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            server.thread.join()
