"""Fixed-destination, offline HTTP adapter. K04 alone starts the request."""
import json
import socket
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from http.client import HTTPException, HTTPResponse
from types import MappingProxyType, SimpleNamespace
from urllib.parse import urlencode, urlsplit

from .records import Gap, Quota, Revision, instant, latest, pages, zone


CALENDAR = ('start', 'end', 'time_zone', 'attendees', 'attendees_complete', 'recurrence')
PROJECTIONS = {'headers': ('headers',), 'body': ('body',), 'calendar': CALENDAR}
LIMIT = 2 ** 20


@dataclass(frozen=True)
class Binding:
    """Trusted connector configuration, never constructed from client parameters."""
    owner: str
    account: str
    agent: str
    remote: str
    source: str
    operation: str
    fields: tuple[str, ...]
    purpose: str = 'compare'

    def path(self, cursor):
        # K02 can project a whole category only. Refuse narrower grants before I/O.
        if self.fields != PROJECTIONS.get(self.operation):
            raise PermissionError
        query = dict(account_id=self.remote)
        if self.operation == 'calendar':
            path = '/calendar'
            query['target'] = self.source
        else:
            path = '/mail'
            # K02's test mailbox is pre-scoped to this source. Its field
            # selector alone is not sufficient to enable a live Gmail route.
            query['source_ref'] = self.source
            query['fields'] = self.operation
        if cursor is not None:
            query['cursor'] = cursor
        return path + '?' + urlencode(query)


def encode(endpoint, binding, cursor):
    path = binding.path(cursor)
    host, port = endpoint
    # No bearer or cookies go to the local fixture.
    return (f'GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n'
            'Accept: application/json\r\nConnection: close\r\n\r\n').encode('ascii')


def receive(reader):
    """All parser reads go through K04's one deadline, including chunked bodies."""
    try:
        with HTTPResponse(SimpleNamespace(makefile=lambda mode: reader)) as response:
            response.begin()
            status = response.status
            if status == 429:
                raise Quota(response.getheader('Retry-After'))
            if status not in (200, 404):
                return status, None
            if response.length is not None and response.length > LIMIT:
                raise Gap('response_limit')
            raw = response.read(LIMIT + 1)
            if response.length or len(raw) > LIMIT:
                raise Gap('incomplete_response')
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise Gap('invalid_response')
            return status, data
    except OSError:
        raise  # K04 records a lost connection as unknown.
    except (ValueError, RecursionError, HTTPException):
        raise Gap('invalid_response') from None


def failure(status, data, operation, cursor):
    if status == 404 and operation != 'calendar' and (
            (data or {}).get('code') == 'history_expired'
            or cursor is not None and (data or {}).get('code') == 'expired_cursor'):
        return 'expired_history'
    if status == 410 and operation == 'calendar':
        return 'expired_sync'
    if 300 <= status < 400:
        return 'redirect_blocked'
    return {401: 'denied', 403: 'denied', 404: 'not_found', 429: 'quota'}.get(status, 'read_failed')


class OfflineTransport:
    """Per-call context keeps concurrent cursors out of the shared policy registry."""
    def __init__(self, url):
        parsed = urlsplit(url)
        if parsed.scheme != 'http' or not parsed.port or parsed.netloc != f'127.0.0.1:{parsed.port}' or (
                parsed.query or parsed.fragment or parsed.path):
            raise PermissionError
        self.endpoints = MappingProxyType(dict.fromkeys(PROJECTIONS, ('127.0.0.1', parsed.port)))
        self._current = ContextVar('google_page')

    def request(self, binding, cursor, account_request):
        binding.path(cursor)
        problems = []
        handle = self._current.set((binding, cursor, problems))
        try:
            result = account_request()
        finally:
            self._current.reset(handle)
        if result is None:
            raise problems[0] if problems else Gap('unknown')
        return result

    @contextmanager
    def __call__(self, *, operation, account_id, agent_id):
        from server.access.transport import AccountTransport
        current = self._current.get(None)
        if not current:
            raise PermissionError
        binding, cursor, problems = current
        if (operation, account_id, agent_id) != (binding.operation, binding.account, binding.agent):
            raise PermissionError
        endpoint = self.endpoints[operation]

        def build(credential, source, fields):
            if (source, fields) != (binding.source, binding.fields):
                raise PermissionError
            return encode(endpoint, binding, cursor)

        def parse(reader):
            try:
                status, data = receive(reader)
            except Quota as exc:
                problems.append(exc)
                return 'failed', None
            except Gap as exc:
                problems.append(exc)
                return 'unknown', None
            if status == 200:
                return 'succeeded', data
            problems.append(Gap(failure(status, data, operation, cursor)))
            return 'failed', None

        with socket.create_connection(endpoint, timeout=5) as connection:
            connection.setblocking(False)
            yield AccountTransport(connection, build, parse)


def _revision(binding, item):
    if not isinstance(item, dict) or item.get('source_ref') != binding.source:
        raise Gap('unbound_source')
    number = item.get('source_revision')
    if item.get('deleted') is True:
        return Revision(binding.source, number, {}, deleted=True)
    if item.get('deleted', False) is not False:
        raise Gap('invalid_deletion')
    if binding.operation == 'calendar':
        interval = item.get('values')
        if not isinstance(interval, dict) or instant(interval.get('start')) >= instant(interval.get('end')):
            raise Gap('invalid_interval')
        if item.get('attendees_complete') is not True:
            raise Gap('partial_attendees')
        if any(key not in item for key in CALENDAR[2:]):
            raise Gap('missing_fields')
        values = {**{k: interval[k] for k in CALENDAR[:2]}, **{k: item[k] for k in CALENDAR[2:]}}
        zone(values['time_zone'])
    elif binding.operation == 'headers':
        headers = item.get('headers')
        if not isinstance(headers, dict) or not {'invite', 'subject', 'author_zone'} <= headers.keys():
            raise Gap('missing_headers')
        zone(headers['author_zone'])
        values = dict(headers={k: headers[k] for k in ('invite', 'subject', 'author_zone')})
    else:
        body = item.get('body')
        if isinstance(body, dict):
            instant(body.get('start'))
            body = {k: body[k] for k in ('start', 'corrects') if k in body}
        elif not isinstance(body, str) or not body.strip():
            raise Gap('missing_body')
        values = dict(body=body)
    return Revision(binding.source, number, values)


def collect(binding, fetch):
    identity = None
    revisions = []
    for page in pages(fetch, 'next'):
        if page.get('account_id') != binding.remote:
            raise Gap('wrong_account')
        stamp = instant(page.get('observed_at'))
        read_id = page.get('read_id')
        if not isinstance(read_id, str) or not read_id.strip():
            raise Gap('missing_read_id')
        if identity is not None and identity != (read_id, stamp):
            raise Gap('changed_baseline')
        identity = read_id, stamp
        if binding.operation == 'calendar':
            if page.get('coverage', 'occurrence') not in ('occurrence', 'complete'):
                raise Gap('partial_range')
            if page.get('next'):
                raise Gap('unexpected_cursor')
            return latest([_revision(binding, page)], binding.source), read_id, stamp
        if (not isinstance(page.get('items'), list)
                or page.get('coverage') != ('partial' if page.get('next') else 'complete')):
            raise Gap('partial_range')
        revisions.extend(_revision(binding, item) for item in page['items'])
    return latest(revisions, binding.source), read_id, stamp
