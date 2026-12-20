import json
from pathlib import Path

from native import run
from tests.K09.wire import Receiver, send
from tests.receiver.client_api import ClientAPI
from checks import authority, examples, now, request

assert run('negative') is None
rejected = json.loads(Path('contracts/handoffs/rejected.json').read_text())['DesktopObservation']
rejected['desktop']['platform'] = 'macos'
with Receiver() as api:
    send(api, 'DesktopObservation', json.dumps(rejected).encode(), 422)
    assert not api.accepted
with ClientAPI(now, authority) as client:
    client.publish(examples['H03'])
    invalid = json.loads(Path('contracts/core/rejected.json').read_text())['H04']
    assert request(client.url, '/v1/proposals/p42/responses', invalid)[0] == 422
    assert not client.responses
print('Scope changes stopped capture; K01 and K09 rejected invalid input')
