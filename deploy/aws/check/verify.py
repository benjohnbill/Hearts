"""Run on Server A as root after deploy.sh --check: python3 verify.py COMMAND

basic            sessions, isolation and a worker result through the web entry point
seed USER TASK   schedule one step (a task named slow-* leaves 20 s to kill the worker)
wait TASK [N]    wait for success and, if given, require assignment revision N
persist TASK     the finished task still has exactly one completion
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

with open('/etc/hearts/check-credentials.json') as file:
    credentials = json.load(file)


def get(task, device=None, history=False):
    headers = {'X-Device-Session': credentials.get(device, device)} if device else {}
    url = 'http://127.0.0.1:8080/v1/tasks/%s/steps/run%s' % (task, '/history' if history else '')
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=5) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def expect(name, actual, wanted):
    if actual != wanted:
        sys.exit('FAIL %s: %r != %r' % (name, actual, wanted))
    print('PASS', name)


def seed(user, task):
    api = subprocess.check_output(['docker', 'ps', '-q', '-f', 'label=com.docker.compose.project=hearts',
                                   '-f', 'label=com.docker.compose.service=api'], universal_newlines=True).strip()
    subprocess.run(['docker', 'exec', api, 'python', '-m', 'server.deploycheck.seed', user, task], check=True)


def wait(task, assignment=None):
    for _ in range(90):
        code, step = get(task, 'check-a.web')
        if code == 200 and step['state'] == 'succeeded':
            break
        time.sleep(1)
    expect('worker result stored', step.get('state'), 'succeeded')
    if assignment:
        expect('assignment revision', step['assignment_revision'], int(assignment))


def persist(task):
    code, history = get(task, 'check-a.web', history=True)
    expect('history readable', code, 200)
    expect('completed once', [step['state'] for step in history].count('succeeded'), 1)
    expect('ordered revisions', [step['state_revision'] for step in history], list(range(1, len(history) + 1)))


def basic():
    task = 'check-%d' % time.time()
    expect('no session', get(task)[0], 403)
    expect('unknown session', get(task, 'unknown')[0], 403)
    expect('unknown task', get(task, 'check-a.web')[0], 404)
    seed('check-a', task)
    expect('another user', get(task, 'check-b.web')[0], 404)
    wait(task)
    fields = ('state', 'state_revision', 'checkpoint')
    web, phone = [[get(task, 'check-a.' + client)[1][key] for key in fields] for client in ('web', 'phone')]
    expect('web and phone sessions agree', web, phone)
    persist(task)
    print('task', task)


if __name__ == '__main__':
    {'basic': basic, 'seed': seed, 'wait': wait, 'persist': persist}[sys.argv[1]](*sys.argv[2:])
