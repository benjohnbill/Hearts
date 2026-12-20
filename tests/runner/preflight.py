"""Inspect committed sources and optional handoffs. Never run commands from evidence."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


SERVER = ('server/bootstrap/__init__.py', 'server/bootstrap/worker.py')
CLIENTS = {
    'web': ('apps/web/package.json', 'apps/web/shell/main.tsx'),
    'android': ('apps/android/app/build.gradle.kts',
                'apps/android/app/src/main/AndroidManifest.xml',
                'apps/android/app/src/main/java/app/hearts/android/MainActivity.kt'),
}


def git(*args):
    return subprocess.check_output(['git', *args], text=True, stderr=subprocess.DEVNULL,
                                   env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_NO_LAZY_FETCH': '1'},
                                   timeout=20).strip()


def remote_heads():
    lines = git('ls-remote', '--heads', 'origin').splitlines()
    return {ref.removeprefix('refs/heads/'): sha for sha, ref in (line.split() for line in lines)
            if ref.startswith('refs/heads/') and re.fullmatch('[0-9a-f]{40}', sha)}


def ancestry_status(revision, tip):
    if not tip:
        return 'UNVERIFIED'
    if revision != tip:
        try:
            git('merge-base', '--is-ancestor', revision, tip)
        except subprocess.CalledProcessError as error:
            if error.returncode != 1 or git('rev-parse', '--is-shallow-repository') == 'true':
                return 'UNVERIFIED'
            return 'PENDING'
    return 'PASS'


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate key')
    return result


def handoff(path):
    record = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique_object)
    revision = record['SHA']
    branch = record['Handoff']['branch']
    evidence = record['Evidence']
    if not (re.fullmatch('[0-9a-f]{40}', revision) and record['Handoff']['server_sha'] == revision
            and isinstance(branch, str) and branch and isinstance(evidence, list) and evidence
            and all(item['sha'] == revision and all(isinstance(item[k], str) and item[k].strip()
                    for k in ('command', 'scope', 'result', 'reference')) for item in evidence)):
        raise ValueError('inconsistent handoff')
    git('check-ref-format', 'refs/heads/' + branch)
    return revision, branch, evidence


def reported_checks(platform, evidence):
    # New reports use (synthetic, PASS). For older reports recognize the full
    # local format, never a success substring in free-form text.
    if platform == 'web':
        expected = {
            'npm run build': (r'같은 작업 공간의 일반 웹 빌드\. 배포 아님', '통과'),
            'make case ID=C00': (r'K01 합성 예제를 사용하는 PC 웹\. 실제 K03 연결은 K03 사례에서 확인',
                                 '양성·음성 종료 코드 0, dirty=false'),
            'make case ID=K03': (
                r'Docker Compose [0-9.]+, PostgreSQL \d+, FastAPI, 별도 worker, 헤드리스 Chrome \d+\. '
                '합성 데이터와 고정 시각으로 새 설치·업그레이드·복구 및 웹 상태 조회 확인',
                r'(?:첫 양성 실행에서 메모리 압박으로 탐색 전 Chrome 시작 시간 초과\. '
                '다른 고부하 작업을 멈춘 뒤 같은 명령과 제한 시간으로 재실행해 )?'
                r'양성·음성 종료 코드 0, dirty=false\. HTTP 필드 20/20, 세션별 403·403·200, '
                r'판본 4와 needs-proof 표시\. H10 전달 5건 중 서로 다른 4건 반영, 중복 반영 0건'),
        }
    else:
        expected = {
            'make case ID=K03': ('Local FastAPI, PostgreSQL, worker, migration and browser',
                                 'PASS 2/2, 20 HTTP checks, Chrome revision 4, 5 trace deliveries and 4 durable applications'),
            'make case ID=N02': (
                r'Isolated API \d+ installed debug APK with independent K01 receiver',
                r'PASS 2/2, 12 Android observations\. View 0, approval 1, stale 0, edit 1, replacement approval 1\. '
                r'TalkBack Stop 1\. Separate retry 1, automatic replay 0\.'),
            'assembleDebug': ('Clean private copy of apps/android', 'PASS 6/6'),
        }
    passed = set()
    for item in evidence:
        command, scope, result = (item[k].strip() for k in ('command', 'scope', 'result'))
        if re.fullmatch(r'(?:\./)?gradlew(?: :[a-zA-Z0-9_-]+:assembleDebug)* :app:assembleDebug', command):
            command = 'assembleDebug'
        elif command == 'assembleDebug':
            continue
        if command not in expected:
            continue
        scope_pattern, result_pattern = expected[command]
        if (scope, result) != ('synthetic', 'PASS') and not (
                re.fullmatch(scope_pattern, scope) and re.fullmatch(result_pattern, result)):
            return 'UNVERIFIED'
        passed.add(command)
    return 'PASS' if passed == set(expected) else 'UNVERIFIED'


def sources(revision):
    components = {'web': ('C00', 'apps/web', CLIENTS['web']),
                  'android': ('N02', 'apps/android', CLIENTS['android']),
                  'server': ('K03', 'server/bootstrap', SERVER)}
    paths = [path for case, folder, _ in components.values() for path in (folder, f'tests/{case}')]
    tree = git('ls-tree', '-r', revision, '--', *paths)
    entries = {entry.split('\t', 1)[1]: entry.startswith('100') for entry in tree.splitlines()}
    status = {}
    for name, (case, folder, files) in components.items():
        if not any(path.startswith((folder + '/', f'tests/{case}/')) for path in entries):
            status[name] = 'PENDING'
            continue
        required = (*files, f'tests/{case}/positive.py', f'tests/{case}/negative.py')
        status[name] = 'PASS' if all(entries.get(path) for path in required) else 'BLOCKED'
    # Absence of a known blocker is not evidence of a deployable configuration.
    status['deployment'] = 'UNVERIFIED'
    if entries.get('server/bootstrap/pg_hba.conf'):
        hba = git('show', revision + ':server/bootstrap/pg_hba.conf')
        if any('trust' in line.partition('#')[0].lower().split() for line in hba.splitlines()):
            status['deployment'] = 'BLOCKED (local database trust)'
    return status


def main(offline):
    head = git('rev-parse', 'HEAD')
    current = git('rev-parse', '--abbrev-ref', 'HEAD')
    heads = {}
    if not offline:
        try:
            heads = remote_heads()
        except (OSError, subprocess.SubprocessError):
            print('UNVERIFIED origin; check connectivity and fetch history')
    trees = {}
    failed = False
    for platform in CLIENTS:
        revision, branch, evidence = head, current, []
        path = os.environ.get(platform.upper() + '_HANDOFF') if not offline else None
        if path:
            try:
                revision, branch, evidence = handoff(path)
            except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
                print('BLOCKED', platform, 'invalid handoff')
                failed = True
                continue
        print(platform, revision)
        if not offline:
            tip = heads.get(branch)
            published = ancestry_status(revision, tip)
            print(published, 'on declared branch;', ancestry_status(revision, heads.get('main')), 'on main')
            if tip:
                print('branch tip', tip, '(exact)' if revision == tip else '(different)')
            if path and published != 'PASS':
                failed = True
        try:
            if revision not in trees:
                trees[revision] = sources(revision)
        except subprocess.CalledProcessError:
            print('UNVERIFIED source; fetch the recorded revision')
            failed = True
            continue
        result = trees[revision]
        print(result[platform], 'source files;', result['server'], 'server;', result['deployment'], 'deployment')
        states = (result[platform], result['server'])
        failed |= 'BLOCKED' in states or (not offline and 'PENDING' in states)
        if not offline:
            checks = reported_checks(platform, evidence)
            print(checks, 'reported synthetic checks; UNVERIFIED live use')
            failed |= bool(path) and checks != 'PASS'
    # This is a source and handoff check, never permission to deploy.
    return int(failed)


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:] == ['--offline']))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        sys.exit('UNVERIFIED Git checkout')
