import json
from threading import Event

from urllib.request import Request, urlopen

from android import (ClientAPI, authority, core, examples, find, now, package, phone, screen,
                     shell, stop_with_talkback, tap)
from tests.receiver import Loopback


class FutureWire(Loopback):
    """Inject an incompatible response on the wire; K01 itself rejects publishing it."""
    def __init__(self, api):
        self.api = api

    def receive(self, method, path, session, body):
        status, result = self.api.receive(method, path, session, body)
        if method == 'GET' and status == 200:
            future = json.loads((core / 'rejected.json').read_text())['unknown']
            return status, dict(future, device_session=session)
        return status, result


def unknown():
    with ClientAPI(now, authority) as api, FutureWire(api) as wire:
        api.publish(examples['H03'])
        with phone(wire):
            find('결정할 일')
            nodes = screen()
            assert any('지원하지 않는' in n['text'] for n in nodes)
            assert not any('시간 변경' in n['text'] for n in nodes)
            assert api.requests and all(r.method == 'GET' for r in api.requests)
    print('Android: unknown required extension blocked before display, responses 0')


step = '/v1/tasks/work-42/steps/move'


class CompatibleWire(Loopback):
    def __init__(self, api):
        self.api = api
        self.add_metadata = False
        self.new_start = None

    def receive(self, method, path, session, body):
        status, result = self.api.receive(method, path, session, body)
        if method == 'GET' and status == 200:
            if path == step + '/history':
                result[-1] = dict(reversed(list(result[-1].items())), caption='진행 이력')
            elif self.add_metadata and path == '/v1/proposals/p42':
                result = dict(reversed(list(result.items())), display_hint='compact')
                result['grant'] = dict(result['grant'], caption='권한')
                result['change'] = dict(result['change'], caption='비교')
                if self.new_start:
                    result['change']['after'] = dict(result['change']['after'], start=self.new_start)
        return status, result


def metadata():
    with ClientAPI(now, authority) as api, CompatibleWire(api) as wire:
        api.publish(dict(examples['H03'], grant=authority['grants'][1], missing_permissions=[]))
        api.publish(examples['H07'])
        with phone(wire, task=True):
            tap('진행 중인 일')
            assert any('작업 중지' in n['text'] for n in screen()), 'optional history hid Stop'
            tap('목록으로')
            tap('일정 시간 변경')
            find('변경안 승인', scroll=True)
            wire.add_metadata = True
            tap('변경안 승인')
            find('승인 응답을 보냈어요')
            assert [r.status for r in api.requests if r.method == 'POST'] == [200]
    print('Android: optional progress and proposal metadata preserved Stop and approval')


def precision():
    change = dict(examples['H03']['change'],
                  before={'start': '2027-01-12T16:00:30+09:00', 'end': '2027-01-12T17:00:00+09:00'},
                  after={'start': '2027-01-12T16:00:45.123456+09:00', 'end': '2027-01-12T17:00:00+09:00'})
    with ClientAPI(now, authority) as api, CompatibleWire(api) as wire:
        api.publish(dict(examples['H03'], change=change, missing_permissions=[], grant=authority['grants'][1]))
        with phone(wire):
            tap('일정 시간 변경')
            find('변경 전')
            text = ' '.join(n['text'] for n in screen())
            assert '16:00:30' in text and '16:00:45.123456' in text, 'hidden seconds or fraction'
            wire.add_metadata = True
            wire.new_start = '2027-01-12T16:00:45.123457+09:00'
            tap('변경안 승인')
            find('16:00:45.123457')
            assert all(r.method == 'GET' for r in api.requests)
    print('Android: exact second and fractional times, material reread change sent no approval')


def progress():
    with ClientAPI(now, authority) as api:
        for kind in ('H03', 'H06', 'terminal', 'H07'):
            api.publish(examples[kind])
        with urlopen(Request(api.url + step, headers={'X-Device-Session': 'web-1'}), timeout=3) as source:
            assert json.load(source)['state_revision'] == 8
        with phone(api, task=True):
            find('결정할 일')
            assert any('진행 중인 일' in n['text'] for n in screen())
            tap('진행 중인 일')
            find('결과 확인 중', '요청 전송', '승인 기록', '11:11', '0 KRW', scroll=True)
            stop_with_talkback(api)
            find('중지 요청을 보냈어요')
            assert [(r.path, r.status) for r in api.requests if r.method == 'POST'] == [
                ('/v1/tasks/work-42/stop', 200)]
            shell('input', 'keyevent', 'KEYCODE_HOME')
            api.publish(examples['complete'])
            shell('am', 'start', '-W', '--activity-reorder-to-front', '-n', package + '/.MainActivity')
            find('변경 확인')
            assert not any('작업 중지' in n['text'] for n in screen())
            assert any(r.path == step + '/history' and r.status == 200 for r in api.requests)
            assert any(r.path == step + '/approval' and r.status == 200 for r in api.requests)
            assert len([r for r in api.requests if r.method == 'POST']) == 1
    print('Android: web to phone, approval record, TalkBack focus then off-target double tap, Stop 1, returned to newer step')


class LateProgress(Loopback):
    """Replay delayed older responses after a successful newer observation."""
    def __init__(self, api):
        self.api = api
        self.late = False
        self.read = Event()

    def receive(self, method, path, session, body):
        status, result = self.api.receive(method, path, session, body)
        if self.late and method == 'GET' and status == 200:
            if path == step:
                result = dict(examples['H07'], device_session=session)
            if path == step + '/history':
                result = result[:-1]
                self.read.set()
        return status, result


def late_progress():
    with ClientAPI(now, authority) as api, LateProgress(api) as wire:
        for kind in ('H03', 'terminal', 'H07', 'complete'):
            api.publish(examples[kind])
        with phone(wire, task=True):
            tap('진행 중인 일')
            find('변경 확인')
            shell('input', 'keyevent', 'KEYCODE_HOME')
            wire.late = True
            shell('am', 'start', '-W', '--activity-reorder-to-front', '-n', package + '/.MainActivity')
            assert wire.read.wait(15), 'resume did not reconcile history'
            nodes = screen()
            assert sum(r.path == step + '/history' for r in api.requests) >= 2
            assert not any('결과 확인 중' in n['text'] or '작업 중지' in n['text'] for n in nodes)
            assert any('최신 상태' in n['text'] for n in nodes)
            reads = sum(r.path == step + '/history' for r in api.requests)
            original = shell('wm', 'user-rotation').split()
            try:
                wire.read.clear()
                shell('wm', 'user-rotation', 'lock', '1')
                assert wire.read.wait(15), 'rotation did not reconcile history'
                nodes = screen()
                assert sum(r.path == step + '/history' for r in api.requests) > reads
                assert not any('작업 중지' in n['text'] or '결과 확인 중' in n['text'] for n in nodes)
                assert any('최신 상태' in n['text'] for n in nodes)
            finally:
                shell('wm', 'user-rotation', *original)
    print('Android: delayed revision blocked on resume and after rotation')
