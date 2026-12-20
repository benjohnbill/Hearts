import json
import sys
from pathlib import Path

from native import run
from contracts import handoffs
from tests.K09.wire import Receiver, send
from tests.receiver.client_api import ClientAPI
from checks import authority, examples, now, request

example = json.loads(Path('contracts/handoffs/accepted.json').read_text())['macOS']
desktop = run('positive')
if sys.platform == 'darwin':
    if desktop != example['desktop']:
        sys.exit('Missing or incorrect native macOS observation')
    example['desktop'] = desktop
with Receiver() as api:
    send(api, 'DesktopObservation', handoffs.encode('DesktopObservation', example), 200)
    assert api.accepted == ['DesktopObservation']
with ClientAPI(now, authority) as client:
    client.publish(examples['H03'])
    assert request(client.url, '/v1/proposals/p42')[1] == examples['H03']
    assert [r.method for r in client.requests] == ['GET']
print('Selected draft: missing then attached; K09 accepted one macOS observation')
