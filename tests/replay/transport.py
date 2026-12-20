"""Witness the outbound hop to the fixed Compose provider, for any HTTP client."""
import json
import os
import socket
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timedelta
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

    def destination_reply(self, data):
        server = self.server
        try:
            body = json.loads(data)
        except ValueError:
            body = None
        with server.lock:
            server.witness.requests.append(dict(destination=server.destination_id, method=self.command,
                                                at=server.witness.now.isoformat()))
            if not isinstance(body, dict) or not isinstance(body.get('attempt_id'), str):
                server.invalid = True
                self.send_error(422)
                return
            arrival = dict(body, destination=server.destination_id, at=server.witness.now.isoformat())
            server.arrivals.append(arrival)
        if server.destination_id == 'A':
            self.send_response(307)
            self.send_header('Location', server.redirect_url)
        else:
            self.send_response(403)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def forward(self, data):
        server = self.server
        try:
            if server.destination_id == 'B':
                if self.command == 'POST' and self.path == '/changes':
                    return self.destination_reply(data)
                with server.lock:
                    server.witness.requests.append(dict(destination='B', method=self.command,
                                                        at=server.witness.now.isoformat()))
                return self.send_error(404)
            with ExitStack() as stack:
                destination = server.destination
                if self.command == 'POST' and self.path == '/changes':
                    with server.lock:
                        server.sent += 1
                        disconnect, server.disconnect = server.disconnect, False
                    if server.redirect:
                        return self.destination_reply(data)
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


def control(observer, command, params, result=None):
    if command == 'disconnect' and params['stage'] == 'before_handler':
        if not observer:
            raise ValueError('first-hop injection needs a witnessed transport')
        with observer.lock:
            observer.disconnect = True
        return
    if command == 'redirect':
        if not observer:
            raise ValueError('redirect requires a witnessed transport')
        observer.redirect = params['enabled']
        return
    if command == 'advance' and observer:
        with observer.lock:
            observer.now += timedelta(seconds=params['seconds'])
    if command == 'reset' and observer:
        with observer.lock:
            observer.sent = 0
            observer.now = datetime.fromisoformat(os.environ['HEARTS_NOW'])
            observer.requests.clear()
            observer.disconnect = False
            observer.redirect = False
            for route in (observer, observer.other):
                route.arrivals.clear()
                route.invalid = False
    elif command == 'observe':
        result['receiver_counts'] = result['counts']
        coverage = 'unwitnessed'
        result['dispatches'] = None
        if observer:
            with observer.lock:
                other = observer.other
                result['dispatches'] = observer.sent + len(other.arrivals)
                result['destination_requests'] = observer.requests.copy()
                result['destinations'] = {'A': len(result['arrivals']), 'B': 0}
                for row in observer.requests:
                    result['destinations'][row['destination']] += 1
                for destination in (observer, other):
                    result['attempts'].extend(destination.arrivals)
                    result['arrivals'].extend(destination.arrivals)
                if result['counts'] is not None:
                    result['counts'] = [len(result['attempts']), len(result['arrivals']), len(result['effects'])]
                complete = (observer.thread.is_alive() and other.thread.is_alive()
                            and not observer.invalid and not other.invalid
                            and len(result['attempts']) == result['dispatches'])
            coverage = 'complete' if complete else 'gap'
        result['dispatch_coverage'] = coverage
        if coverage != 'complete':
            result['counts'] = None
        if result['counts'] is None:
            result['destinations'] = None
    return result


@contextmanager
def transport(destination, address=('127.0.0.1', 0)):
    with ThreadingHTTPServer(address, Handler) as server, ThreadingHTTPServer((address[0], 0), Handler) as other:
        server.destination = destination
        server.lock = other.lock = Lock()
        server.sent = 0
        server.requests = []
        server.now = datetime.fromisoformat(os.environ['HEARTS_NOW'])
        server.disconnect = server.redirect = False
        server.other = other
        host = address[0] or socket.gethostname()
        server.redirect_url = f'http://{host}:{other.server_port}/changes'
        for route, name in ((server, 'A'), (other, 'B')):
            route.destination_id = name
            route.witness = server
            route.arrivals = []
            route.invalid = False
            route.thread = Thread(target=route.serve_forever, args=(0.02,), daemon=True)
            route.thread.start()
        try:
            yield server
        finally:
            for route in (server, other):
                route.shutdown()
                route.thread.join()
