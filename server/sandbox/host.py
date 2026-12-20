"""Local execution host. Only the trusted K03 worker gets the returned mount."""
import json
import os
import socketserver
import subprocess
import tempfile
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from threading import Thread
from uuid import uuid4

from server.sandbox.wire import LIMIT, receive, release, send


class _RemovalFailed(RuntimeError):
    pass


@cache
def _image():
    import yaml

    image = yaml.safe_load(Path('compose/K08.yaml').read_text())['services']['sandbox']['image']
    info, = json.loads(subprocess.check_output(['docker', 'image', 'inspect', image], timeout=5))
    return info['Id'], set(info['Config']['Env'])


def _isolated(name, mounts, environment):
    # Verify the actual guest before transferring any data. Compose extensions,
    # Docker proxy defaults and daemon settings can all change the effective config.
    guest, = json.loads(subprocess.check_output(['docker', 'inspect', name], timeout=5))
    image, defaults = _image()
    config, host = guest['Config'], guest['HostConfig']
    return (guest['Image'] == image and config['User'] == '65534:65534'
            and set(config['Env']) == defaults | set(environment)
            and host['NetworkMode'] == 'none' and host['PidMode'] in ('', 'private')
            and host['IpcMode'] == 'private' and host['ReadonlyRootfs']
            and not host['Privileged'] and not host['Devices'] and not host['CapAdd']
            and host['CapDrop'] == ['ALL'] and 'no-new-privileges:true' in host['SecurityOpt']
            and 0 < host['Memory'] <= host['MemorySwap'] <= 512 * 1024 * 1024
            and 0 < host['PidsLimit'] <= 256 and 0 < host['NanoCpus'] <= 1_000_000_000
            and len(guest['Mounts']) == len(mounts)
            and all(m['Type'] == 'bind' and not m['RW'] and mounts.get(m['Source']) == m['Destination']
                    for m in guest['Mounts']))


@contextmanager
def _guest(mounts=None):
    name = 'hearts-sandbox-' + uuid4().hex
    command = ['docker', 'compose', 'run', '-d', '--rm', '--no-deps', '--name', name]
    environment = ['HOME=/tmp']
    if mounts:
        environment.extend(['LD_LIBRARY_PATH=/browser/lib', 'FONTCONFIG_FILE=/browser/fonts.conf'])
        for source, target in mounts.items():
            command.extend(['-v', f'{source}:{target}:ro'])
        for entry in environment:
            command.extend(['-e', entry])
    subprocess.run([*command, 'sandbox'], stdout=subprocess.DEVNULL, check=True, timeout=15)
    try:
        if not _isolated(name, mounts or {}, environment):
            raise PermissionError('unsafe sandbox')
        yield name
    finally:
        try:
            subprocess.run(['docker', 'rm', '-f', name], stdout=subprocess.DEVNULL, check=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as error:
            raise _RemovalFailed from error


def _run(name, source):
    with tempfile.TemporaryFile() as data:
        data.write(source.encode())
        data.seek(0)
        with subprocess.Popen(['docker', 'exec', '-i', name, 'timeout', '-k', '1', '8', 'python', '-I', '-'],
                              stdin=data, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
            output = process.stdout.read(LIMIT + 1)
            if len(output) > LIMIT:
                process.kill()
                raise ValueError('program output too large')
            return {'exit': process.wait(timeout=2), 'output': output.decode(errors='replace')}


def _browse(options, reader, writer, request):
    script = Path(__file__).with_name('page.cjs').read_text()
    with _guest(options) as name:
        command = ['docker', 'exec', '-i', name, '/browser/node', '-e', script]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                while request != {'action': 'close'}:
                    if request.get('prepare') not in ('open', 'text', 'click', 'download', 'saved'):
                        raise PermissionError('unsupported browser action')
                    payload = release(reader, writer, request)
                    if payload is None:
                        break
                    send(process.stdin, payload)
                    send(writer, receive(process.stdout))
                    request = receive(reader)
                send(process.stdin, {'action': 'close'})
                process.stdin.close()
                if process.wait(timeout=5):
                    raise RuntimeError('browser failed to close')
            finally:
                if process.poll() is None:
                    process.kill()
    send(writer, {'closed': True})


class _Handler(socketserver.StreamRequestHandler):
    timeout = 30

    def handle(self):
        request = receive(self.rfile)
        try:
            match request:
                case {'prepare': 'python'}:
                    with _guest() as name:
                        payload = release(self.rfile, self.wfile, request)
                        result = {'closed': True} if payload is None else _run(name, payload['python'])
                    send(self.wfile, result)
                case {'prepare': 'open'} if self.server.browser:
                    _browse(self.server.browser, self.rfile, self.wfile, request)
        except _RemovalFailed:
            send(self.wfile, {'failed': 'cleanup'})
        except PermissionError:
            send(self.wfile, {'failed': 'unsafe'})


@contextmanager
def runtime(*, browser=False):
    from server.sandbox.browser_runtime import stage

    with tempfile.TemporaryDirectory() as root:
        directory = Path(root) / 'channel'
        directory.mkdir()
        address = str(directory / 'execute')
        with socketserver.ThreadingUnixStreamServer(address, _Handler) as server:
            server.browser = stage(Path(root)) if browser else None
            os.chmod(address, 0o600)
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield f'{directory}:/run/hearts:ro'
            finally:
                server.shutdown()
                thread.join()
