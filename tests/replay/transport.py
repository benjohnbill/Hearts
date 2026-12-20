"""Witness the outbound HTTP hop to each fixed destination before opening its connection."""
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
        self.handle_request(None)

    def do_POST(self):
        self.connection.settimeout(5)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            data = self.rfile.read(size) if 0 < size <= 65536 else b''
        except (ValueError, TimeoutError):
            data = b''
        self.handle_request(data)

    def event(self, data):
        try:
            body = json.loads(data)
        except ValueError:
            body = None
        if not isinstance(body, dict) or not isinstance(body.get('attempt_id'), str):
            self.server.state.invalid = True
            body = {}
        return dict(body, destination=self.server.name, at=self.server.state.now.isoformat())


class Recipient(Handler):
    """Private HTTP destinations. Neither can mutate the calendar."""

    def handle_request(self, data):
        state = self.server.state
        with state.lock:
            state.requests.append(dict(destination=self.server.name, method=self.command, at=state.now.isoformat()))
            if self.command == 'POST' and self.path == '/changes':
                state.arrivals.append(self.event(data))
        if self.command != 'POST' or self.path != '/changes':
            self.send_response(404)
        elif self.server.name == 'A':
            self.send_response(307)
            self.send_header('Location', state.redirect_url)
        else:
            self.send_response(403)
        self.send_header('Content-Length', '0')
        self.end_headers()


class Witness(Handler):
    def handle_request(self, data):
        state = self.server.state
        name = self.server.name
        with state.lock:
            change = self.command == 'POST' and self.path == '/changes'
            routed = name == 'B' or change and state.redirect
            destination = self.server.recipient if routed else state.provider
            disconnect = change and name in state.disconnect
            if change:
                state.sent[name] += 1
                state.disconnect.discard(name)
                if routed:
                    state.attempts.append(self.event(data))
        try:
            with ExitStack() as stack:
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
                    if reply.status == 307:
                        self.send_header('Location', reply.getheader('Location'))
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
        except ConnectionError:
            # Preserve response loss; do not synthesize a provider result.
            self.close_connection = True


class Observation:
    def __init__(self, provider):
        self.provider = provider
        self.lock = Lock()
        self.threads = []
        self.reset()

    def reset(self):
        self.sent = {'A': 0, 'B': 0}
        self.now = datetime.fromisoformat(os.environ['HEARTS_NOW'])
        self.disconnect = set()
        self.requests = []
        self.attempts = []
        self.arrivals = []
        self.redirect = self.invalid = self.gap = False

    def observe(self, result):
        result['dispatches'] = None if self.gap else sum(self.sent.values())
        result['destination_dispatches'] = None if self.gap else self.sent.copy()
        result['destination_requests'] = self.requests.copy()
        result['destinations'] = {'A': len(result['arrivals']), 'B': 0}
        for row in self.requests:
            result['destinations'][row['destination']] += 1
        result['attempts'].extend(self.attempts)
        result['arrivals'].extend(self.arrivals)
        if result['counts'] is not None:
            result['counts'] = [len(result['attempts']), len(result['arrivals']), len(result['effects'])]
        complete = (all(thread.is_alive() for thread in self.threads) and not self.invalid
                    and len(result['attempts']) == result['dispatches']
                    and len(self.attempts) == len(self.arrivals))
        result['dispatch_coverage'] = 'complete' if complete else 'gap'


def control(observer, command, params, result=None):
    if command == 'observe':
        result['receiver_counts'] = result['counts']
        result['dispatch_coverage'] = 'unwitnessed'
        result['dispatches'] = None
    if observer:
        with observer.lock:
            if command == 'disconnect' and params['stage'] == 'before_handler':
                observer.disconnect.add(params.get('destination', 'A'))
            elif command == 'redirect':
                observer.redirect = params['enabled']
            elif command == 'gap':
                observer.gap = True
            elif command == 'advance':
                observer.now += timedelta(seconds=params['seconds'])
            elif command == 'reset':
                observer.reset()
            elif command == 'observe':
                observer.observe(result)
    elif command == 'redirect' or command == 'disconnect' and params['stage'] == 'before_handler':
        raise ValueError('first-hop injection requires a witnessed transport')
    if command == 'observe':
        if result['dispatch_coverage'] != 'complete':
            result['counts'] = None
        if result['counts'] is None:
            result['destinations'] = None
    return result


@contextmanager
def transport(destination, address=('127.0.0.1', 0)):
    state = Observation(destination)
    with ExitStack() as stack:
        for name in ('A', 'B'):
            target = stack.enter_context(ThreadingHTTPServer(('127.0.0.1', 0), Recipient))
            public = stack.enter_context(ThreadingHTTPServer(address if name == 'A' else (address[0], 0), Witness))
            public.recipient = f'127.0.0.1:{target.server_port}'
            if name == 'A':
                state.server_port = public.server_port
            else:
                host = address[0] or socket.gethostname()
                state.redirect_url = f'http://{host}:{public.server_port}/changes'
            for listener in (target, public):
                listener.state = state
                listener.name = name
                thread = Thread(target=listener.serve_forever, args=(0.02,), daemon=True)
                thread.start()
                state.threads.append(thread)
                stack.callback(thread.join)
                stack.callback(listener.shutdown)
        yield state
