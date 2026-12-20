"""Run the offline CLI first, then host replay and the joined K02/K04 case."""
import socket
from urllib.parse import urlsplit

from server.google.read.records import Gap
from server.google.read.wire import Binding, CALENDAR, collect, encode, failure, receive
from tests.C01.cli import exercise
from tests.K03.fixture import cluster, compose
from tests.replay import replay


def host_read(url, operation):
    """No credentials. Use the product HTTP codec on the host witnessing this replay."""
    host = urlsplit(url)
    endpoint = host.hostname, host.port
    calendar = operation == 'calendar'
    binding = Binding('demo-user', 'demo-personal', 'career', 'demo-personal',
                      'demo-calendar/cal-42' if calendar else 'mail-2',
                      operation, CALENDAR if calendar else (operation,))

    def fetch(cursor):
        with socket.create_connection(endpoint, timeout=5) as connection:
            connection.sendall(encode(endpoint, binding, cursor))
            with connection.makefile('rb') as reader:
                status, data = receive(reader)
        if status != 200:
            raise Gap(failure(status, data, operation, cursor))
        return data

    return collect(binding, fetch)


def no_changes(run):
    view = run.control('observe')
    assert view['dispatch_coverage'] == 'complete' and view['counts'] == [0, 0, 0]
    assert view['destination_requests'] == [] and view['dispatches'] == 0
    return view['reads']


def case(negative):
    exercise(negative)
    with replay(witnessed=True) as run:
        if negative:
            from unittest import TestCase
            run.control('scope', mail=['headers'])
            with TestCase().assertRaisesRegex(Gap, 'denied'):
                host_read(run.url, 'body')
            assert [r['status'] for r in no_changes(run)] == [403]
        else:
            newer = dict(source_ref='mail-2', source_revision=2, body={'start': '2027-01-12T16:00:00+09:00'})
            older = dict(newer, source_revision=1, body={'start': '2027-01-12T13:00:00+09:00'})
            run.control('pages', pages=[[], [newer, newer], [], [older]])
            item, read_id, _ = host_read(run.url, 'body')
            assert item.number == 2 and item.values['body'] == newer['body'] and read_id == 'm0'
            assert len(no_changes(run)) == 4
    with cluster(), replay(witnessed=True, compose=True) as run:
        if negative:
            run.control('fail_read', path='/calendar', status=410)
            run.control('fail_read', path='/mail', status=404)
        compose('run', '--no-deps', '--rm', '-T', 'worker', 'python', '-m', 'tests.C01.joined',
                'negative' if negative else 'positive', run.url)
        reads = no_changes(run)
        if negative:
            assert [(row['path'], row['status']) for row in reads] == [
                ('/calendar', 410), ('/calendar', 200), ('/mail', 404)]
        else:
            assert [row['fields'] for row in reads] == [['headers'], ['body'], list(CALENDAR), ['body']]
        assert all(r['account_id'] == 'demo-personal' for r in reads)
        print('K02/K04: verified read counts and scope, no extra request after withdrawal, zero writes')
        if negative:
            compose('run', '--no-deps', '--rm', '-T', 'worker', 'python', '-m', 'tests.C01.failures')
