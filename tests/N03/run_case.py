import json
import os
import subprocess
from pathlib import Path

from contracts import core, handoffs
from tests.K09.wire import Receiver, send, authority, now
from tests.K01.checks import request
from tests.receiver.client_api import ClientAPI


def run(case):
    output = Path(os.environ['HEARTS_FIXTURE']) / 'output'
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_NOLOGO='1',
               DOTNET_GENERATE_ASPNET_CERTIFICATE='false', DOTNET_ADD_GLOBAL_TOOLS_TO_PATH='false',
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true')
    projects = ['tests/N03/Cases.csproj']
    if case == 'positive':
        projects.append('apps/windows/Hearts.Windows.csproj')
    for project in projects:
        subprocess.run(['dotnet', 'build', project, '--disable-build-servers', '--artifacts-path',
                        output, '-p:NuGetAudit=false'], env=env, check=True)
    # Deliver a Task's control status from an independently provisioned K01 peer.
    accepted = json.loads(Path('contracts/core/accepted.json').read_text())['H07']
    rejected = json.loads(Path('contracts/core/rejected.json').read_text())['H07']
    with ClientAPI(now, authority) as peer:
        peer.publish(json.loads(core.encode('H07', accepted)))
        status, progress = request(peer.url, '/v1/tasks/work-42/steps/move')
        assert status == 200 and progress == accepted
    records = [progress]
    if case == 'negative':
        records.extend([rejected, dict(progress, contract_version='2.0.0'),
                        dict(progress, required_extensions=['future']),
                        dict(progress, owner_id='other'), dict(progress, step_id='other'),
                        dict(progress, state_revision=9, state='stopped'),
                        dict(progress, state_revision=9, control_holder='demo-user')])
    app = ['dotnet', output / 'bin/Cases/debug/Cases.dll', case]
    trace = output / 'network'
    result = subprocess.run(['strace', '-f', '-o', trace, '-e', 'trace=network', *app],
                            env=env, input=json.dumps(records), capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(f'C# observation case failed: {result.stderr.splitlines()[:1]}')
    assert 'AF_INET' not in trace.read_text(), 'The device-only monitor opened an Internet socket'
    reports = []
    for line in result.stdout.splitlines():
        if line.startswith('REPORT '):
            reports.append(json.loads(line.removeprefix('REPORT ')))
        else:
            print(line)
    with Receiver() as api:
        if case == 'positive':
            assert [r['desktop']['attachment_missing'] for r in reports] == [True, False]
            for report in reports:
                assert report['desktop']['platform'] == 'windows'
                send(api, 'DesktopObservation', handoffs.encode('DesktopObservation', report), 200)
            assert api.accepted == ['DesktopObservation', 'DesktopObservation']
        else:
            assert not reports
            bad = json.loads(Path('contracts/handoffs/rejected.json').read_text())['DesktopObservation']
            send(api, 'DesktopObservation', json.dumps(bad).encode(), 422)
            assert not api.accepted
    print('Independent desktop receiver:', len(reports), 'authorized; no IP socket in C# monitor')
