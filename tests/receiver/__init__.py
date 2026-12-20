"""Ephemeral, loopback-only receivers. Observation is available to the harness, not HTTP clients."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import Self


def error(status: int, code: str) -> tuple[int, dict]:
    return status, {'code': code}


class Loopback:
    def _session(self, headers):
        return headers.get('X-Device-Session')

    def __enter__(self) -> Self:
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # Paths and request contents never belong in logs.

            def do_GET(self):
                self.reply(None)

            def do_POST(self):
                self.connection.settimeout(2)
                try:
                    size = int(self.headers.get('Content-Length', '0'))
                    body = json.loads(self.rfile.read(size)) if size > 0 else None
                except (ValueError, TimeoutError):
                    body = None
                self.reply(body if isinstance(body, dict) else None)

            def reply(self, body):
                status, result = receiver.receive(self.command, self.path,
                                                  receiver._session(self.headers), body)
                data = json.dumps(result, allow_nan=False, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
