"""Run only on a disposable HeartsN02 AVD, port 5580, private adb server 15037.

Put adb on PATH, set JAVA_HOME and ANDROID_HOME, then make case ID=N02.
No USB, default server, cloud device or desktop window is used.
"""
import json
import os
import re
import shutil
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


def adb(*args):
    return subprocess.check_output(['adb', '-P', '15037', '-s', 'emulator-5580', *args], timeout=30)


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
def phone(api, *, task=False):
    port = api.url.split(':')[-1]
    adb('reverse', 'tcp:' + port, 'tcp:' + port)
    try:
        assert shell('pm', 'clear', package) == 'Success'
        shell('am', 'start', '-W', '-n', package + '/.MainActivity', '--ei', 'port', port,
              '--es', 'session', 'phone-1', '--es', 'proposal', 'p42', '--es', 'now', now.isoformat(),
              *(['--es', 'task', 'work-42', '--es', 'step', 'move'] if task else []))
        yield
    finally:
        shell('am', 'force-stop', package)
        adb('reverse', '--remove', 'tcp:' + port)


def stop_with_talkback():
    # The disposable Google APIs image includes TalkBack. Never replace an existing service.
    assert shell('getprop', 'ro.boot.qemu.avd_name') == 'HeartsN02'
    settings = ('enabled_accessibility_services', 'accessibility_enabled', 'touch_exploration_enabled')
    previous = {key: shell('settings', 'get', 'secure', key) for key in settings}
    assert previous[settings[0]] in ('', 'null')
    service = 'com.google.android.marvin.talkback/.TalkBackService'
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
        # Accessibility tree dumps suspend services. Use keyboard focus while the reader is active.
        shell('input', 'keyevent', 'KEYCODE_TAB')
        shell('input', 'keyevent', 'KEYCODE_TAB')
        shell('input', 'keyevent', 'KEYCODE_ENTER')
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
    left, top, right, bottom = map(int, re.findall(r'\d+', node['bounds']))
    shell('input', 'tap', str((left + right) // 2), str((top + bottom) // 2))
