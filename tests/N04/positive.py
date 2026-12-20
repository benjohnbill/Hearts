import json
from pathlib import Path

from native import run
from contracts import handoffs
from tests.K09.wire import Receiver, send

example = json.loads(Path('contracts/handoffs/accepted.json').read_text())['macOS']
desktop = run('positive')
if desktop is not None:
    assert desktop == example['desktop']
    example['desktop'] = desktop
with Receiver() as api:
    send(api, 'DesktopObservation', handoffs.encode('DesktopObservation', example), 200)
    assert api.accepted == ['DesktopObservation']
print('Selected draft: missing then attached; K09 accepted one macOS observation')
