"""Run only on a disposable HeartsN02 AVD, port 5580, private adb server 15037.

Use API 36 Google APIs with TalkBack 16 (default focus color and gestures),
-no-window -no-audio, portrait 390x844 mdpi. Put adb on PATH with access to the
private emulator console, set JAVA_HOME and ANDROID_HOME, then make case ID=N02.
No USB, default server, cloud device or desktop window is used.
"""
import json
import os
import re
import shutil
import struct
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree

from tests.receiver.client_api import ClientAPI

core = Path('contracts/core')
examples = json.loads((core / 'accepted.json').read_text())
authority = json.loads((core / 'authority.json').read_text())
now = datetime.fromisoformat(os.environ['HEARTS_NOW']) + timedelta(minutes=51)
package = 'app.hearts.android'


def adb(*args, data=None):
    return subprocess.check_output(['adb', '-P', '15037', '-s', 'emulator-5580', *args],
                                   input=data, timeout=30)


def shell(*args):
    return adb('shell', *args).decode().strip()


def install():
    # Build inside the runner's disposable HOME, shared only by this pair of cases.
    project = Path(os.environ['TMPDIR']) / 'android'
    shutil.copytree('apps/android', project, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('build', '.gradle', '.kotlin', 'local.properties'))
    subprocess.run([project / 'gradlew', '--max-workers=3', '--no-daemon',
                    '-Pkotlin.compiler.execution.strategy=in-process',
                    '-Dorg.gradle.jvmargs=-Xmx1536m', ':app:assembleDebug'],
                   cwd=project, check=True)
    assert shell('getprop', 'ro.kernel.qemu') == '1'
    assert shell('getprop', 'ro.boot.qemu.avd_name') == 'HeartsN02', 'requires disposable HeartsN02'
    assert shell('getprop', 'sys.boot_completed') == '1'
    apk = project / 'app/build/outputs/apk/debug/app-debug.apk'
    if 'package:' + package in shell('pm', 'list', 'packages', package).splitlines():
        assert b'Success' in adb('uninstall', package)
    assert b'Success' in adb('install', str(apk))
    manifest = shell('dumpsys', 'package', package)
    for permission in ('POST_NOTIFICATIONS', 'ACCESS_FINE_LOCATION', 'ACCESS_COARSE_LOCATION', 'RECORD_AUDIO'):
        assert 'android.permission.' + permission in manifest
    assert 'com.google.firebase.MESSAGING_EVENT' in manifest


@contextmanager
def phone(api, *, task=False, proposal=True, transport=None):
    port = api.url.split(':')[-1]
    adb('reverse', 'tcp:' + port, 'tcp:' + port)
    try:
        assert shell('pm', 'clear', package) == 'Success'
        if transport is not None:
            binding = json.dumps(dict(port=int(port), device_session='phone-1', transport=transport))
            adb('shell', 'run-as', package, 'sh', '-c', "'mkdir -p files && cat > files/synthetic-session.json'",
                data=binding.encode())
        shell('am', 'start', '-W', '-n', package + '/.MainActivity', '--ei', 'port', port,
              '--es', 'session', 'phone-1', '--es', 'now', now.isoformat(),
              *(['--es', 'proposal', 'p42'] if proposal else []),
              *(['--es', 'task', 'work-42', '--es', 'step', 'move'] if task else []))
        yield
    finally:
        shell('am', 'force-stop', package)
        adb('reverse', '--remove', 'tcp:' + port)


def center(node):
    left, top, right, bottom = map(int, re.findall(r'\d+', node['bounds']))
    return (left + right) // 2, (top + bottom) // 2


def physical_point(point):
    # `input tap` bypasses touch exploration. The emulator touchscreen uses
    # physical display coordinates, even when Android overrides the resolution.
    physical, *overrides = re.findall(r'(\d+)x(\d+)', shell('wm', 'size'))
    logical = overrides[-1] if overrides else physical
    return [str(v * int(p) // int(l)) for v, p, l in zip(point, physical, logical)]


@contextmanager
def touch(coords):
    assert b'OK' in adb('emu', 'event', 'mouse', *coords, '0', '1')
    try:
        yield
    finally:
        assert b'OK' in adb('emu', 'event', 'mouse', *coords, '0', '0')


def await_focus(bounds):
    left, top, right, bottom = bounds
    x, y = (left + right) // 2, (top + bottom) // 2
    edges = ((left + 1, y), (right - 2, y), (x, top + 1), (x, bottom - 2))
    end = time.monotonic() + 12
    while not focus_ring(edges):
        assert time.monotonic() < end, 'TalkBack did not move accessibility focus'


def focus_ring(edges):
    # UIAutomator would suspend services here. Check TalkBack's green focus
    # indicator on all four edges of the accessible button instead.
    frame = adb('exec-out', 'screencap')
    width, height, fmt = struct.unpack_from('<III', frame)
    assert fmt == 1 and len(frame) == width * height * 4 + 16
    for px, py in edges:
        red, green, blue = struct.unpack_from('BBB', frame, 16 + (py * width + px) * 4)
        if green <= max(red, blue) + 60:
            return False
    return True


def stop_with_talkback(api):
    # The disposable Google APIs image includes TalkBack. Never replace an existing service.
    assert shell('getprop', 'ro.boot.qemu.avd_name') == 'HeartsN02'
    settings = ('enabled_accessibility_services', 'accessibility_enabled', 'touch_exploration_enabled')
    previous = {key: shell('settings', 'get', 'secure', key) for key in settings}
    assert previous[settings[0]] in ('', 'null')
    service = 'com.google.android.marvin.talkback/.TalkBackService'
    # Identify the control by its accessible text, never by a fixed screen location.
    nodes = screen()
    x, y = center(next(n for n in nodes if n['text'] == '작업 중지'))
    heading = center(next(n for n in nodes if n['text'] == '작업 상태' and n['clickable'] == 'false'))
    first = next(n for n in nodes if n['text'])
    stop = next((l, t, r, b) for l, t, r, b in (
        map(int, re.findall(r'\d+', n['bounds'])) for n in nodes if n['clickable'] == 'true'
    ) if l < x < r and t < y < b)
    try:
        shell('settings', 'put', 'secure', settings[0], service)
        shell('settings', 'put', 'secure', settings[1], '1')
        end = time.monotonic() + 15
        while time.monotonic() < end:
            state = shell('dumpsys', 'accessibility')
            if 'Bound services:{Service[label=TalkBack' in state and 'touchExplorationEnabled=true' in state:
                break
            time.sleep(.2)
        else:
            raise AssertionError('TalkBack was not bound on the disposable emulator')
        # On first-run dismiss the notification permission prompt without enabling it.
        focus = next(line for line in shell('dumpsys', 'window').splitlines() if 'mCurrentFocus=' in line)
        if 'com.google.android.permissioncontroller' in focus:
            shell('input', 'keyevent', 'KEYCODE_BACK')
        # Binding precedes the reader's initial focus event, which otherwise
        # steals focus back from the first touch.
        await_focus(tuple(map(int, re.findall(r'\d+', first['bounds']))))
        with touch(physical_point((x, y))):
            await_focus(stop)
        assert all(r.method == 'GET' for r in api.requests)
        # Double-tap on a non-actionable heading, not on the button. Only the
        # screen reader can activate the accessibility-focused Stop this way.
        point = physical_point(heading)
        for down in ('1', '0', '1', '0'):
            assert b'OK' in adb('emu', 'event', 'mouse', *point, '0', down)
        end = time.monotonic() + 10
        while all(r.method == 'GET' for r in api.requests) and time.monotonic() < end:
            time.sleep(.1)
        assert any(r.method == 'POST' for r in api.requests), 'missing TalkBack activation'
        assert 'Bound services:{Service[label=TalkBack' in shell('dumpsys', 'accessibility')
    finally:
        for key, value in previous.items():
            if value in ('null', ''):
                shell('settings', 'delete', 'secure', key)
            else:
                shell('settings', 'put', 'secure', key, value)


def screen():
    xml = adb('exec-out', 'uiautomator', 'dump', '/dev/tty')
    root = ElementTree.fromstring(xml[:xml.index(b'</hierarchy>') + len(b'</hierarchy>')])
    return [node.attrib for node in root.iter('node') if node.get('package') == package]


def find(*labels, scroll=False):
    pending = set(labels)
    end = time.monotonic() + 35
    while time.monotonic() < end:
        nodes = screen()
        for node in nodes:
            pending = {s for s in pending if s not in node['text'] and s not in node['content-desc']}
            if not pending:
                return node
        if scroll and nodes:
            width, height = map(int, shell('wm', 'size').split()[-1].split('x'))
            shell('input', 'swipe', str(width // 2), str(height * 3 // 4),
                  str(width // 2), str(height // 3), '350')
    raise AssertionError(f'Missing accessible Android labels: {pending}')


def tap(text):
    node = find(text, scroll=True)
    assert node['enabled'] == 'true'
    shell('input', 'tap', *map(str, center(node)))
