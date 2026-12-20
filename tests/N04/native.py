import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


def github(path):
    with urlopen('https://api.github.com/repos/benjohnbill/Hearts/actions/' + path, timeout=15) as response:
        return json.load(response)


def run(case):
    if sys.platform == 'linux':
        # K00 runs on pinned Linux tools. Require independent macOS evidence;
        # the local contract replay alone is never a native pass.
        inputs = ['.github/workflows/macos.yml', 'apps/macos', 'tests/N04', 'tests/K01',
                  'tests/K09', 'tests/receiver', 'contracts/core', 'contracts/handoffs']
        if subprocess.check_output(['git', 'status', '--porcelain', '--', *inputs]):
            sys.exit('Uncommitted native inputs have no macOS evidence')
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
        branch = subprocess.check_output(['git', 'branch', '--show-current'], text=True).strip()
        if branch not in ('work/N04', 'integrate/k-01'):
            sys.exit('No trusted macOS workflow for this branch')
        runs = github(f'runs?event=push&branch={quote(branch, safe="")}&head_sha={revision}')
        match = next((r for r in runs['workflow_runs'] if r['path'] == '.github/workflows/macos.yml'
                      and r['head_sha'] == revision and r['head_branch'] == branch
                      and r['head_repository']['full_name'] == 'benjohnbill/Hearts'
                      and r['event'] == 'push'), None)
        if not match or match['conclusion'] != 'success':
            sys.exit(f'No successful {branch} macOS run for {revision}')
        jobs = github(f"runs/{match['id']}/jobs")
        native = next(job for job in jobs['jobs'] if job['name'] == 'native' and 'macos-15' in job['labels'])
        assert native['head_sha'] == revision and native['conclusion'] == 'success'
        passed = {s['name'] for s in native['steps'] if s['conclusion'] == 'success'}
        assert {'Build macOS helper', f'{case.title()} native case'} <= passed
        print('Native evidence:', match['html_url'], revision, case)
        return None

    if sys.platform != 'darwin':
        sys.exit('Expected the macOS runner or Linux K00 verifier')
    output = Path(os.environ['HEARTS_FIXTURE']) / case
    sources = [p for p in Path('apps/macos').glob('*.swift') if p.name != 'main.swift']
    subprocess.run(['swiftc', '-parse-as-library', *sources, f'tests/N04/{case}.swift', '-o', output], check=True)
    # Native code has no network route; only the separate contract harness uses loopback.
    profile = '(version 1) (allow default) (deny network-outbound (remote ip "*:*"))'
    result = subprocess.run(['/usr/bin/sandbox-exec', '-p', profile, output], capture_output=True)
    if result.returncode:
        print(f'{case} native case failed: {result.returncode}')
        if result.returncode == 1:
            print(result.stdout.decode())
        sys.exit(1)
    return json.loads(result.stdout)
