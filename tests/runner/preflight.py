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


def contains(revision, tip):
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


def handoff(path):
    record = json.loads(Path(path).read_text(encoding='utf-8'))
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
    passed = {item['command'] for item in evidence if item['result'] == '통과'
              or re.match(r'^PASS(?:$|[\s,:])', item['result'])
              or '양성·음성 종료 코드 0, dirty=false' in item['result']}
    if 'make case ID=K03' not in passed:
        return 'UNVERIFIED'
    if platform == 'web':
        ready = {'npm run build', 'make case ID=C00'} <= passed
    else:
        ready = 'make case ID=N02' in passed and any(':app:assembleDebug' in cmd.split() for cmd in passed)
    return 'PASS' if ready else 'UNVERIFIED'


def sources(revision):
    paths = [*SERVER, *(path for files in CLIENTS.values() for path in files)]
    tree = git('ls-tree', '-r', revision, '--', *paths, 'server/bootstrap/pg_hba.conf')
    files = {entry.split('\t', 1)[1] for entry in tree.splitlines() if entry.startswith('100')}
    status = {name: 'PASS' if set(SERVER + client) <= files else 'BLOCKED'
              for name, client in CLIENTS.items()}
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
            published = contains(revision, tip)
            print(published, 'on declared branch;', contains(revision, heads.get('main')), 'on main')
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
        failed |= result[platform] != 'PASS'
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
