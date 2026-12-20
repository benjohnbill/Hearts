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
    # The two existing handoff formats describe local checks, not live verification.
    expected = {'make case ID=K03': ('Local FastAPI,', 'Docker Compose ')}
    if platform == 'web':
        expected['make case ID=C00'] = ('K01 합성 예제',)
        expected['npm run build'] = ('같은 작업 공간의 일반 웹 빌드.',)
    else:
        expected['make case ID=N02'] = ('Isolated API ',)
        expected['assembleDebug'] = ('Clean private copy of apps/android',)
    passed = set()
    for item in evidence:
        command, scope, result = (item[k].strip() for k in ('command', 'scope', 'result'))
        if re.fullmatch(r'(?:\./)?gradlew(?: :[a-zA-Z0-9_-]+:assembleDebug)* :app:assembleDebug', command):
            command = 'assembleDebug'
        elif command == 'assembleDebug':
            continue
        if command not in expected:
            continue
        if scope != 'synthetic' and not scope.startswith(expected[command]):
            return 'UNVERIFIED'
        if re.search(r'\b(?:fail(?:ed|ure)?|blocked|error)\b|실패|dirty=true', result, re.I):
            return 'UNVERIFIED'
        if not (result == '통과' or re.match(r'^PASS(?:$|[\s,:])', result)
                or re.match(r'^(?:첫 양성 실행.*재실행해 )?양성·음성 종료 코드 0, dirty=false(?:$|\.)', result)):
            return 'UNVERIFIED'
        passed.add(command)
    return 'PASS' if passed == set(expected) else 'UNVERIFIED'


def sources(revision):
    paths = [*SERVER, *(path for files in CLIENTS.values() for path in files)]
    tree = git('ls-tree', '-r', revision, '--', *paths, 'server/bootstrap/pg_hba.conf',
               'tests/C00/positive.py', 'tests/N02/positive.py', 'tests/K03/positive.py')
    files = {entry.split('\t', 1)[1] for entry in tree.splitlines() if entry.startswith('100')}
    status = {}
    for name, case in (('web', 'C00'), ('android', 'N02')):
        if not {f'tests/{case}/positive.py', 'tests/K03/positive.py'} <= files:
            status[name] = 'PENDING'
        else:
            status[name] = 'PASS' if set(SERVER + CLIENTS[name]) <= files else 'BLOCKED'
    # Absence of a known blocker is not evidence of a deployable configuration.
    status['deployment'] = 'UNVERIFIED'
    if 'server/bootstrap/pg_hba.conf' in files:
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
        print(result[platform], 'source files;', result['deployment'], 'deployment')
        failed |= result[platform] == 'BLOCKED' or (not offline and result[platform] != 'PASS')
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
