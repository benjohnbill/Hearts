import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml


# Reject credential files and common literal assignments, never echo a match.
CREDENTIAL = re.compile(
    rb'-----BEGIN [\w ]*PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}|'
    rb'\b(?:gh[pousr]_|github_pat_|sk-)[\w-]{12,}|Bearer\s+[\w.~-]{10,}',
    re.I,
)
FIELD = rb'\w*(?:api[_-]?key|access[_-]?key(?:_id)?|token|secret|password)'
ASSIGNMENT = re.compile(
    rb'''(?<!\$\{)\b''' + FIELD + rb'''["']?[ \t]*[:=][ \t]*'''
    rb'''(?="((?:[^"\\\r\n]|\\.)+)"|'((?:[^'\\\r\n]|\\.)+)'|([^\s"'][^\r\n]*))''',
    re.I,
)


# Compose substitutes plain and required references. A default or suffix is literal data.
REFERENCE = re.compile(rb'\$(?:[a-z_]\w*|\{[a-z_]\w*(?::?\?[^{}\r\n]*)?\})', re.I)


def contains_secret(data, *, source=False):
    if CREDENTIAL.search(data):
        return True
    for match in ASSIGNMENT.finditer(data):
        double, single, plain = match.groups()
        # Look ahead so a source expression cannot hide another key on the same line.
        # In code retain the bare-token heuristic; config literals have no minimum length.
        if source and plain and not re.match(rb'\S{10}', plain):
            continue
        value = double or single or plain.partition(b' #')[0].rstrip()
        if not REFERENCE.fullmatch(value):
            return True
    return False


def compose_contains_secret(data):
    # Inspect each file before Compose interpolates variables or merges overrides.
    # Read nodes, not constructed objects: YAML tags, aliases and duplicate keys
    # must not execute code or hide a literal behind a later value.
    if CREDENTIAL.search(data):
        return True
    pending = list(yaml.compose_all(data, Loader=yaml.BaseLoader))
    seen = set()
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                if (isinstance(key, yaml.ScalarNode) and isinstance(value, yaml.ScalarNode)
                        and re.fullmatch(FIELD, key.value.encode(), re.I)
                        and value.value and not REFERENCE.fullmatch(value.value.encode())):
                    return True
                pending.extend((key, value))
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)
        else:
            scalar = node.value.encode()
            name, _, value = scalar.partition(b'=')
            if value and re.fullmatch(FIELD, name, re.I) and not REFERENCE.fullmatch(value):
                return True
            if contains_secret(scalar):
                return True
    return False


def tools(env):
    versions = {'python': platform.python_version(), 'pyyaml': yaml.__version__}
    commands = {
        'make': ['make', '--version'],
        'git': ['git', '--version'],
        'docker': ['docker', '--version'],
        'compose': ['docker', 'compose', 'version', '--short'],
    }
    for name, command in commands.items():
        raw = subprocess.check_output(command, env=env, text=True)
        versions[name] = re.search(r'\d+\.\d+\.\d+', raw)[0]
    if versions != json.loads(Path('tests/runner/tools.lock.json').read_text()):
        sys.exit('runtime mismatch: see tests/runner/tools.lock.json')
    return versions


def git(*args):
    return subprocess.check_output(['git', *args])


def changed(*args):
    return {Path(os.fsdecode(name)) for name in git(*args, '-z').split(b'\0') if name}


def boundaries(owner):
    if owner not in items:
        sys.exit('undeclared work item')
    allowed = {Path(name) for name in items[owner]['paths']}
    allowed.update((Path('tests', owner), Path('contracts/ext', owner)))
    return allowed


plan = json.loads(git('show', 'HEAD:docs/implementation/dependencies.json'))
items = {item['id']: item for item in plan['items']}
case = os.environ.get('ID', '')
branch = git('rev-parse', '--abbrev-ref', 'HEAD').decode().strip()
owner = branch.removeprefix('work/') if branch.startswith('work/') else case
staged = sys.argv[1] == 'staged'


def audit(compose_files):
    if staged:
        paths = changed('diff', '--cached', '--no-renames', '--name-only', 'HEAD')
    else:
        paths = changed('diff', '--no-renames', '--name-only', 'HEAD')
        paths.update(changed('ls-files', '--others', '--exclude-standard'))
    if paths:
        allowed = boundaries(owner)
        for path in paths:
            if not allowed.intersection(path.parents) and path not in allowed:
                sys.exit('undeclared path')

    inputs = paths | compose_files
    if not staged:
        inputs.update(Path('tests/runner').glob('*.py'))
        if case in items:
            inputs.update(Path('tests', case).glob('*.py'))
    for path in inputs:
        if staged:
            entry = git('ls-files', '--stage', '--', path)
            if not entry:
                continue
            if not entry.startswith(b'100'):
                sys.exit('undeclared file type')
            data = git('show', f':{path}')
        else:
            if path.resolve() != Path.cwd() / path:
                sys.exit('undeclared symlink')
            if not path.is_file():
                continue
            data = path.read_bytes()
        try:
            if path in compose_files:
                sensitive = compose_contains_secret(data)
            else:
                sensitive = path.name.startswith('.env') or contains_secret(data, source=path.suffix == '.py')
            if sensitive:
                sys.exit('possible secret in input')
            if path.suffix == '.py':
                compile(data, str(path), 'exec')
            if path.suffix == '.json':
                json.loads(data)
        except yaml.YAMLError:
            sys.exit('Compose configuration failed')
        except (SyntaxError, ValueError):
            sys.exit('invalid syntax in Python or JSON input')
    return bool(paths)


if Path(tempfile.gettempdir()).resolve().is_relative_to(Path.cwd()):
    sys.exit('temporary storage must be outside the checkout')
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    plugin = Path.home() / '.docker/cli-plugins/docker-compose'
    if plugin.is_file():
        target = home / '.docker/cli-plugins/docker-compose'
        target.parent.mkdir(parents=True)
        target.symlink_to(plugin)
    if staged:
        # Resolve extensions and their relative dependencies from the index only.
        checkout = home / 'index'
        git('checkout-index', '--all', f'--prefix={checkout}/')
        flags = ['-f', 'compose.yaml']
        for extension in sorted(checkout.glob('compose/*.yaml')):
            flags.extend(['-f', str(extension.relative_to(checkout))])
    else:
        checkout = Path.cwd()
        flags = os.environ['HEARTS_COMPOSE_FLAGS'].split()
    compose_files = {Path(name) for name in flags[1::2]}
    dirty = audit(compose_files)
    scripts = [Path('tests', case, name + '.py') for name in ('positive', 'negative')]
    if sys.argv[1] == 'case' and (case not in items or not all(script.is_file() for script in scripts)):
        sys.exit('missing case: both positive.py and negative.py are required')
    project = hashlib.sha256(os.fsencode(Path.cwd())).hexdigest()[:16]
    env = {
        **{key: os.environ[key] for key in ('JAVA_HOME', 'ANDROID_HOME', 'ANDROID_SDK_ROOT') if key in os.environ},
        'HEARTS_HOST': '127.0.0.1',
        'HEARTS_PORT': '0',
        'COMPOSE_PROJECT_NAME': 'hearts-' + project,
        'COMPOSE_DISABLE_ENV_FILE': '1',
        'COMPOSE_FILE': os.pathsep.join(str(checkout / name) for name in flags[1::2]),
        'PYTHONDONTWRITEBYTECODE': '1',
        'PATH': os.environ['PATH'],
        'HOME': tmp,
        'TMPDIR': tmp,
        'GRADLE_USER_HOME': str(home / '.gradle'),
        'ANDROID_USER_HOME': str(home / '.android'),
        'JAVA_TOOL_OPTIONS': f'-Duser.home={tmp}',
        'npm_config_cache': str(home / '.npm'),
        'PYTHONPATH': str(Path.cwd()),
        'HEARTS_NOW': '2027-01-11T10:10:00+09:00',
    }
    if not staged:
        versions = tools(env)
    config = subprocess.run(['docker', 'compose', *flags, 'config', '--quiet'],
                            cwd=checkout, env=env, capture_output=True)
    if config.returncode:
        sys.exit('Compose configuration failed')
    if staged or sys.argv[1] == 'check':
        sys.exit(0)
    output = Path(tempfile.mkdtemp(prefix='hearts-'))
    revision = git('rev-parse', 'HEAD').decode().strip()
    results = {}
    for script in scripts:
        env['HEARTS_FIXTURE'] = tempfile.mkdtemp(dir=tmp)
        with (output / f'{script.stem}.private.log').open('w+b') as log:
            run = subprocess.run([sys.executable, '-B', script], env=env, stdout=log, stderr=log)
            log.seek(0)
            if any(contains_secret(line) for line in log):
                log.truncate(0)
                sys.exit('possible secret in case output')
        results[script.stem] = run.returncode
        dirty |= audit(compose_files)
    report = {
        'revision': revision,
        'dirty': dirty,
        'platform': platform.system(),
        'tools': versions,
        'inputs': {'id': case, 'clock': env['HEARTS_NOW'], 'mode': 'synthetic'},
        'results': results,
    }
    path = output / 'evidence.json'
    path.write_text(json.dumps(report, indent=2) + '\n')
    print('evidence:', path)
    sys.exit(int(any(results.values())))
