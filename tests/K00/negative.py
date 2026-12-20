"""Exercise public commands in a disposable Git checkout, never the caller's index."""
import json
import os
import shutil
import subprocess
from pathlib import Path

root = Path(os.environ['HEARTS_FIXTURE'])
assert not list(root.iterdir())


def run(*args, **kwargs):
    return subprocess.run(args, cwd=root, capture_output=True, text=True, **kwargs)


def git(*args):
    return run('git', *args, check=True).stdout.strip()


def source(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


git('init', '-q', '-b', 'work/K00')
objects = source('rev-parse', '--path-format=absolute', '--git-path', 'objects')
(root / '.git/objects/info/alternates').write_text(objects + '\n')
git('update-ref', 'HEAD', source('rev-parse', 'HEAD'))
git('read-tree', 'HEAD')
git('checkout-index', '--all')
# Handoff evidence is untrusted input. Test it without a remote or live accounts.
shutil.copy('tests/runner/preflight.py', root / 'tests/runner/preflight.py')
preflight = ['python3', '-IB', 'tests/runner/preflight.py']
revision = git('rev-parse', 'HEAD')
report = root.parent / 'handoff.json'
report.write_text(json.dumps({
    'SHA': revision, 'Handoff': {'branch': 'work/K00', 'server_sha': revision},
    'Evidence': [{'sha': '0' * 40, 'command': 'private-example', 'scope': 'local',
                  'result': 'PASS', 'reference': 'private-example'}],
}))
invalid = run(*preflight, env={**os.environ, 'ANDROID_HANDOFF': str(report)})
assert invalid.returncode != 0 and 'BLOCKED android invalid handoff' in invalid.stdout
assert 'private-example' not in invalid.stdout + invalid.stderr
report.unlink()
config_files = ['Makefile', 'compose.yaml']
for name in config_files:
    shutil.copy(name, root)
shutil.copytree('tests/runner', root / 'tests/runner', dirs_exist_ok=True)
# Exercise a permitted local edit even when the caller's checkout is clean.
with (root / 'compose.yaml').open('a') as config:
    config.write('\n# Offline fixture input\n')
cases = root / 'tests/K00'
cases.mkdir(exist_ok=True)
(cases / 'positive.py').write_text("print('private-example')\n")
negative = cases / 'negative.py'
negative.unlink(missing_ok=True)
command = ['make', '--no-print-directory', 'case', 'ID=K00']
missing = run(*command)
assert missing.returncode != 0 and 'missing' in missing.stderr


def evidence(result, *, dirty=True):
    assert 'private-example' not in result.stdout + result.stderr
    path = Path(result.stdout.strip().removeprefix('evidence: '))
    assert path.is_absolute() and not path.is_relative_to(root)
    report = path.read_text()
    assert 'private-example' not in report
    data = json.loads(report)
    assert data['tools']['python'] == source_version
    assert set(data['tools']) == {'git', 'make', 'python', 'pyyaml', 'docker', 'compose'}
    assert data['revision'] == git('rev-parse', 'HEAD')
    assert data['dirty'] is dirty
    assert data['inputs']['clock'] == '2027-01-11T10:10:00+09:00'
    return data['results']


source_version = subprocess.check_output(['python3', '--version'], text=True).split()[1]
negative.write_text("raise SystemExit('private-example')\n")
failed = run(*command)
assert failed.returncode != 0
assert evidence(failed) == {'positive': 0, 'negative': 1}

negative.write_text("print('private-example')\n")
permitted = root / 'contracts/ext/K00/sample.json'
permitted.parent.mkdir(parents=True, exist_ok=True)
permitted.write_text('{}')
assert evidence(run(*command, check=True)) == {'positive': 0, 'negative': 0}
forbidden = root / 'contracts/ext/K000'
forbidden.mkdir()
(forbidden / 'sample.json').write_text('{}')
violation = run(*command)
assert violation.returncode != 0 and 'undeclared' in violation.stderr
shutil.rmtree(forbidden)
assert not git('remote')

marker = 'synthetic-sensitive-marker'
permitted.write_text(json.dumps({'api_key': marker}))
blocked = run(*command)
assert blocked.returncode != 0 and 'secret' in blocked.stderr
assert marker not in blocked.stdout + blocked.stderr
permitted.write_text('{}')

check = ['make', '--no-print-directory', 'check']
run(*check, check=True)
negative.write_text('if :\n')
invalid = run(*check)
assert invalid.returncode != 0 and 'syntax' in invalid.stderr
negative.write_text("print('private-example')\n")

hook = ['git', '-c', 'core.hooksPath=tests/runner', 'hook', 'run', 'pre-commit']
git('update-index', '--add', '--', str(permitted.relative_to(root)))
run(*hook, check=True)
permitted.write_text(json.dumps({'api_key': marker}))
git('update-index', '--', str(permitted.relative_to(root)))
permitted.write_text('{}')
rejected = run(*hook)
assert rejected.returncode != 0 and 'secret' in rejected.stderr
assert marker not in rejected.stdout + rejected.stderr

git('update-index', '--', str(permitted.relative_to(root)))
settings = cases / 'settings.yaml'
for field, quote in [('description', '"'), ('password', '"'), ('password', "'")]:
    value = f'{marker} with spaces!'
    settings.write_text(f'{field}: {quote}{value}{quote}\n')
    git('update-index', '--add', '--', str(settings.relative_to(root)))
    for gate in (check, hook):
        result = run(*gate)
        if field == 'description':
            assert result.returncode == 0
        else:
            assert result.returncode != 0 and 'secret' in result.stderr
            assert marker not in result.stdout + result.stderr
settings.unlink()
git('update-index', '--remove', '--', str(settings.relative_to(root)))

negative.write_text("from pathlib import Path\nPath('undeclared-output').touch()\n")
escaped = run(*command)
assert escaped.returncode != 0 and 'undeclared' in escaped.stderr
(root / 'undeclared-output').unlink()

negative.write_text("print('API_' + 'KEY=' + 'synthetic-sensitive-marker')\n")
leak = run(*command)
assert leak.returncode != 0 and 'secret' in leak.stderr
assert marker not in leak.stdout + leak.stderr

negative.write_text(
    "import os\nfrom pathlib import Path\n"
    "assert 'SYNTHETIC_MARKER' not in os.environ\n"
    "assert not list(Path(os.environ['HEARTS_FIXTURE']).iterdir())\n"
    "for name in ('GRADLE_USER_HOME', 'npm_config_cache'):\n"
    "    assert Path(os.environ[name]).is_relative_to(os.environ['HOME'])\n"
    f"assert os.environ['COMPOSE_PROJECT_NAME'] != {os.environ['COMPOSE_PROJECT_NAME']!r}\n"
)
run(*command, env={**os.environ, 'SYNTHETIC_MARKER': marker}, check=True)


def checkpoint():
    git('add', '--', *config_files, 'tests/runner', 'tests/K00')
    baseline = git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                   'commit-tree', git('write-tree'), '-m', 'Offline runner fixture')
    git('update-ref', 'HEAD', baseline)
    assert not git('status', '--porcelain')


checkpoint()
assert evidence(run(*command, check=True), dirty=False) == {'positive': 0, 'negative': 0}
offline = run(*preflight, '--offline', check=True)
assert offline.stdout.count('PASS source files') == 2 and 'PASS deployment' not in offline.stdout
git('update-index', '--force-remove', 'apps/android/app/src/main/java/app/hearts/android/MainActivity.kt')
missing_client = git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     'commit-tree', git('write-tree'), '-p', git('rev-parse', 'HEAD'), '-m', 'Missing client')
before = git('rev-parse', 'HEAD')
git('update-ref', 'HEAD', missing_client)
absent = run(*preflight, '--offline')
assert absent.returncode != 0 and 'BLOCKED source files' in absent.stdout
git('update-ref', 'HEAD', before)
git('read-tree', 'HEAD')

# Even when the checkout ends clean, the second case consumed a local change.
(cases / 'positive.py').write_text("from pathlib import Path\nPath('tests/K00/transient').touch()\n")
negative.write_text("from pathlib import Path\nPath('tests/K00/transient').unlink()\n")
checkpoint()
assert evidence(run(*command, check=True)) == {'positive': 0, 'negative': 0}
assert not git('status', '--porcelain')

git('switch', '-qc', 'work/K02')
run(*check, check=True)

extension = root / 'compose/K02.yaml'
extension.parent.mkdir(exist_ok=True)
valid = 'services:\n  offline:\n    read_only: true\n'
malformed = 'services: [\n'
for staged, working, reject, accept in (
    (malformed, valid, hook, check),
    (valid, malformed, check, hook),
):
    extension.write_text(staged)
    git('update-index', '--add', '--', str(extension.relative_to(root)))
    extension.write_text(working)
    result = run(*reject)
    assert result.returncode != 0 and 'Compose' in result.stderr
    run(*accept, check=True)


def compose_password(value, *, as_list=False):
    field = 'POSTGRES_PASSWORD'
    entry = f'- "{field}={value}"' if as_list else f'{field}: {value}'
    extension.write_text(f'services:\n  offline:\n    environment:\n      {entry}\n')
    git('update-index', '--', str(extension.relative_to(root)))


for literal in (f'{marker}!', '${X:-abc}'):
    compose_password(literal)
    for gate in (check, hook):
        result = run(*gate)
        assert result.returncode != 0 and 'secret' in result.stderr
        assert literal not in result.stdout + result.stderr

# The runner supplies a synthetic clock, not the developer's environment.
compose_password('"${HEARTS_NOW:?synthetic fixture variable required}"')
for gate in (check, hook):
    run(*gate, check=True)

compose_password('"${HEARTS_DB_PASSWORD:?synthetic fixture variable required}"')
for gate in (check, hook):
    result = run(*gate)
    assert result.returncode != 0 and 'Compose' in result.stderr

# A clean checkout still supplies the extension to Compose.
compose_password(marker)
checkpoint()
for gate in (check, hook):
    result = run(*gate)
    assert result.returncode != 0 and 'secret' in result.stderr
    assert marker not in result.stdout + result.stderr

# A quoted list entry is one scalar: the surrounding quotes are not data.
compose_password('${HEARTS_NOW:?clock required}', as_list=True)
checkpoint()
reference = extension.read_text()
for gate in (check, hook):
    run(*gate, check=True)

# Keep only the literal in the index, then only in the working copy.
compose_password(marker, as_list=True)
literal_entry = extension.read_text()
for working, reject, accept in ((reference, hook, check), (literal_entry, check, hook)):
    extension.write_text(working)
    result = run(*reject)
    assert result.returncode != 0 and 'secret' in result.stderr
    assert marker not in result.stdout + result.stderr
    run(*accept, check=True)
    git('update-index', '--', str(extension.relative_to(root)))
