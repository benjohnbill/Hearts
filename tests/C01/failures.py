"""Controlled socket failures against the real K04 transport and PostgreSQL."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tests.C01.joined import connected
from server.state import now


@contextmanager
def scripted():
    queue, requests = deque(), []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append((self.path, self.headers.get('Authorization')))
            if not queue:
                self.send_error(500)
                return
            result = queue.popleft()
            if callable(result):
                result = result()
            if result is None:
                return
            status, payload = result if isinstance(result, tuple) else (200, result)
            self.send_response(status)
            if status == 429:
                self.send_header('Retry-After', '180')
            if status == 307:
                self.send_header('Location', url + '/forbidden')
            data = json.dumps(payload).encode()
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as listener:
        url = f'http://127.0.0.1:{listener.server_port}'
        thread = Thread(target=listener.serve_forever, args=(.01,), daemon=True)
        thread.start()
        try:
            yield url, queue, requests
        finally:
            listener.shutdown()
            thread.join(5)
    assert not queue
    for path, auth in requests:
        assert auth is None and urlsplit(path).path == '/mail'
        params = parse_qs(urlsplit(path).query)
        assert params['source_ref'] == ['mail-2']
        assert params['fields'] == ['body'] and params['account_id'] == ['demo-personal']


def page(number, *, more=None, **changes):
    item = dict(source_ref='mail-2', source_revision=number, body={'start': '2027-01-12T16:00:00+09:00'})
    result = dict(read_id=f'm{number}', observed_at=now().isoformat(), account_id='demo-personal',
                  items=[item], next=more, coverage='partial' if more else 'complete')
    return result | changes


def run():
    with scripted() as (url, queue, requests), connected(url) as (registry, client, grants, read):
        queue.extend([page(2), page(3, more='part'), None])
        first = read('body')
        assert first.observation['source_revision'] == 2
        interrupted = read('body', signal='lost-response')
        assert interrupted.gap == 'unknown' and interrupted.last_complete == first.last_complete
        assert read('body').gap == 'unknown' and len(requests) == 3
        assert 'cursor=part' in requests[-1][0]
        # A new delivery starts from the last complete baseline, not the interrupted page.
        queue.extend([page(3, more='a'), (404, {'code': 'expired_cursor'}), page(3)])
        restored = read('body', signal='next-delivery')
        assert restored.observation['source_revision'] == 3 and restored.history_gap == 'expired_history'
        assert 'cursor' not in requests[3][0] and 'cursor' not in requests[5][0]
        queue.extend([page(4, more='ordinary'), (404, {'code': 'unavailable'})])
        assert read('body', signal='provider-fault').gap == 'not_found'
        assert len(requests) == 8
        for reply, expected in [
            (page(3), 'replayed_read'),
            (page(4, observed_at='2027-01-11T11:30:00+09:00'), 'stale_observation'),
            (page(4, items=[dict(source_ref='not-granted', source_revision=4)]), 'unbound_source'),
            ((307, {}), 'redirect_blocked'), ((403, {}), 'denied'), (page(2), 'late_revision'),
            (page(4, items=[]), 'missing_revision'), (page(4, account_id='other'), 'wrong_account'),
            (page(4, items=[dict(source_ref='mail-2', source_revision=4)]), 'missing_body'),
            (page(4, items=[dict(source_ref='mail-2', source_revision=4, body={'start': 'invalid'})]),
             'invalid_time'),
        ]:
            before = len(requests)
            queue.append(reply)
            result = read('body', signal='refresh')
            assert result.gap == expected and not result.observation and len(requests) == before + 1
        queue.extend([page(4, more='loop'), page(4, more='loop')])
        assert read('body', signal='cursor').gap == 'invalid_cursor'
        queue.append(page(4, items=[dict(source_ref='mail-2', source_revision=4, deleted=True)]))
        tombstone = read('body', signal='removed').observation
        assert tombstone['kind'] == 'delete' and not tombstone['fields_read'] and 'values' not in tombstone
        before = len(requests)
        for op in ('body', 'headers'):
            with TestCase().assertRaises(PermissionError):
                read(op, signal='late')
        assert len(requests) == before
        assert client.call('/v1/access/history')[2]['outcome'] == 'unknown'

    with scripted() as (url, queue, requests), connected(url) as (registry, client, grants, read):
        ready, resume = Event(), Event()

        def slow():
            ready.set()
            assert resume.wait(5)
            return page(2)

        queue.extend([slow, page(3)])
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(read, 'body')
            try:
                assert ready.wait(5)
                assert read('body', signal='newer').observation['source_revision'] == 3
            finally:
                resume.set()
            assert pending.result(5).gap == 'superseded'
        ready.clear()
        resume.clear()
        queue.append(slow)
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(read, 'body', signal='race')
            try:
                assert ready.wait(5)
                client.revoke(grants['body'][1])
            finally:
                resume.set()
            with TestCase().assertRaises(PermissionError):
                pending.result(5)
        assert len(requests) == 3
        original = grants['body'][0]
        with registry.policies['authenticated']((client.credential,), account_id=original['account_id'],
                                                agent_id='career', grant_id=original['grant_id']) as (tx, _):
            assert not tx.connection.execute('SELECT 1 FROM google_read_state').fetchall()
    with scripted() as (url, queue, requests), connected(url) as (_, client, grants, read):
        queue.append(page(2))
        assert read('body').observation
        with patch.dict(os.environ, HEARTS_NOW='2027-01-11T10:25:00+09:00'):
            queue.append(page(2, read_id='fresh'))
            assert read('body').observation['read_id'] == 'fresh'
            queue.append((429, {}))
            assert read('body', signal='over-quota').gap == 'quota'
            assert read('body', signal='immediate').gap == 'quota'
            assert len(requests) == 3
        with patch.dict(os.environ, HEARTS_NOW='2027-01-11T10:28:00+09:00'):
            queue.append(page(3))
            assert read('body').observation['source_revision'] == 3
        assert len(requests) == 4
    print('K04: unknown response, 404 recovery, missing fields, redirect, races and deletion verified')


if __name__ == '__main__':
    run()
