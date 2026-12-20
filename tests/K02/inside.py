"""Exercise the replay URL like an uninstrumented HTTP caller on K03's state network."""
import json
import subprocess

from tests.replay import replay


consumer = '''
import json, sys
from urllib.request import urlopen
from urllib.error import HTTPError
url = sys.argv[1]
with urlopen(url + '/calendar', timeout=3) as event:
    assert json.load(event)['source_revision'] == 7
for route in ('/control', '/history', '/effects'):
    try:
        urlopen(url + route, timeout=3)
    except HTTPError as exc:
        assert exc.code == 404
    else:
        raise AssertionError('evaluator route available')
with urlopen(url + '/changes', sys.argv[2].encode(), timeout=3) as change:
    assert json.load(change) == {'revision': 8}
with urlopen(url + '/calendar', timeout=3) as event:
    assert json.load(event)['source_revision'] == 8
'''


redirect = '''
import sys
from http.client import HTTPConnection
from urllib.parse import urlsplit

origin = urlsplit(sys.argv[1])
a = HTTPConnection(origin.netloc, timeout=3)
a.request('POST', '/changes', sys.argv[2])
with a.getresponse() as response:
    assert response.status == 307
    destination = urlsplit(response.getheader('Location'))
assert destination.hostname == origin.hostname and destination.port != origin.port
b = HTTPConnection(destination.netloc, timeout=3)
b.request('POST', destination.path, sys.argv[2])
with b.getresponse() as response:
    assert response.status == 403
'''


def verify(delivery):
    try:
        with replay(witnessed=True, compose=True) as run:
            run.control('advance', seconds=3060)
            run.control('scope', write=True)
            subprocess.run(['docker', 'compose', 'run', '--no-deps', '--rm', '-T', 'replay-consumer',
                            'python', '-I', '-c', consumer, run.url, json.dumps(delivery)], check=True)
            assert run.control('observe')['counts'] == [1, 1, 1]
            print('Internal Compose consumer: same calendar, isolated HTTP, witnessed 1/1/1')
            run.control('reset')
            run.control('scope', write=True)
            run.control('redirect', enabled=True)
            subprocess.run(['docker', 'compose', 'run', '--no-deps', '--rm', '-T', 'replay-consumer',
                            'python', '-I', '-c', redirect, run.url, json.dumps(delivery)], check=True)
            assert run.control('observe')['destinations'] == {'A': 1, 'B': 1}
            print('Internal HTTP 307: second isolated destination reachable and observed')
    finally:
        subprocess.run(['docker', 'compose', 'down', 'replay-consumer'], check=True)
