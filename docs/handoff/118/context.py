"""Read committed Hearts #118 context. Never switch branches or execute fetched code."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
REPO = 'benjohnbill/Hearts'
BASE = 'fa9bbc3a43b4bfe8ef1b7f3a2753b66bac571b6e'
GUIDES = {'1': '01-decision.md', '2': '02-memory.md', '3': '03-android.md'}
MEMORY = ('server/memory', 'server/migrations/M01', 'tests/M01', 'tests/D13')
SHARED = ('server/calendar/decision', 'server/responses', 'server/evidence', 'SPEC.md')
PATHS = {
    '1': ('server/verification', 'server/restart', 'tests/C08', 'tests/C09', 'tests/C16'),
    '2': MEMORY,
    '3': ('apps/android/delivery', 'server/fcm', 'server/delivery', 'apps/web/alerts', 'tests/D02', 'tests/D04'),
}


def read(*args):
    try:
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                                errors='replace', timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def git(*args):
    return read('git', *args)


def remote_main(refresh):
    remote = 'refs/remotes/origin/main'
    if refresh:
        url = git('remote', 'get-url', 'origin') or ''
        if url.removesuffix('.git').lower() not in {
                prefix + REPO.lower() for prefix in
                ('https://github.com/', 'git@github.com:', 'ssh://git@github.com/')}:
            print('origin 주소가 표준 Hearts 주소와 다릅니다. 원본 저장소를 별도로 확인하세요.')
            return None
        if git('fetch', '--no-tags', '--no-recurse-submodules', 'origin',
               'refs/heads/main:' + remote) is None:
            print('fetch 실패. 아래 내용은 로컬 기준이며 최신 여부는 미확인입니다.')
        else:
            print('origin/main 갱신 성공')
    else:
        print('로컬 참조만 확인합니다. 최신 GitHub 상태는 미확인입니다.')
    return git('rev-parse', '--verify', remote)


def show_ci(sha):
    result = read('gh', 'api', '--hostname', 'github.com',
                  f'repos/{REPO}/actions/runs?branch=main&event=push&head_sha={sha}&per_page=10',
                  '--jq', '.workflow_runs[] | [.name, .conclusion // .status, .html_url] | @tsv')
    print('동일 main SHA의 CI', result or '미확인 (실행 없음 또는 gh 접근 불가)', sep='\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=GUIDES)
    parser.add_argument('--refresh', action='store_true', help='Fetch origin/main and read GitHub Actions')
    args = parser.parse_args()
    head = git('rev-parse', '--verify', 'HEAD')
    if not head:
        parser.error('Git 작업 트리에서 실행하세요.')
    print('담당 안내', 'docs/handoff/118/' + GUIDES[args.role])
    print('현재 작업', git('branch', '--show-current') or 'detached', head)
    print('미커밋 변경', '없음' if git('status', '--porcelain') == '' else '확인 필요')
    remote = remote_main(args.refresh)
    target = remote or head
    print('조회 기준', 'origin/main' if remote else 'HEAD (원격 미확인)', target)
    if git('rev-parse', '--is-shallow-repository') == 'true':
        print('얕은 복제본입니다. 과거 이력 및 커밋 포함 여부가 불완전할 수 있습니다.')
    for ref, label in ((target, '조회 기준'), (head, 'HEAD')):
        included = git('merge-base', '--is-ancestor', BASE, ref) is not None
        print(label, 'D13 fa9bbc3 포함' if included else 'D13 포함 미확인. 실제 코드를 대조하세요.')
    paths = sorted(set(MEMORY + SHARED + PATHS[args.role] + ('docs/handoff/118',)))
    if remote:
        print('HEAD에 없는 main 이력 / main에 없는 HEAD 이력',
              git('rev-list', '--left-right', '--count', f'{target}...{head}') or '미확인')
        changes = git('diff', '--no-ext-diff', '--name-status', head, target, '--', *paths)
        print('관련 경로 차이 (HEAD → 조회 기준)', '미확인' if changes is None else changes or '없음', sep='\n')
    for title, scope in [('② Memory 이력', MEMORY), ('담당 및 공통 코드 이력', paths)]:
        history = git('log', '-10', '--no-merges', '--format=%h %as %an %s', target, '--', *scope)
        print(title, history or '사용 가능한 이력 없음', sep='\n')
    if args.refresh and remote:
        show_ci(target)


if __name__ == '__main__':
    main()
