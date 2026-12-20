from copy import deepcopy
from pathlib import Path

from browser import ClientAPI, authority, browser, examples, now

with ClientAPI(now, authority) as api:
    api.publish(examples['corrected'])
    browser(Path(__file__).with_name('closed.mjs'), api)
    assert [r.response_id for r in api.requests if r.method == 'POST'] == [examples['H04']['response_id']]
    assert any(r.method == 'GET' and r.status == 409 for r in api.requests)
    print('Keyboard focus restored on conflict; one independent rejection only')

with ClientAPI(now, authority) as api:
    corrected = deepcopy(examples['corrected'])
    corrected['change']['time_zone'] = 'America/New_York'
    api.publish(corrected)
    browser(Path(__file__).with_name('invalid-time.mjs'), api)
    assert all(r.method == 'GET' for r in api.requests)
    print('Skipped and repeated local times: neither submitted')

with ClientAPI(now, authority) as api:
    api.publish(examples['H07'])
    api.publish(examples['H03'])
    api.publish(examples['H06'])
    browser(Path(__file__).with_name('approval.mjs'), api)
    assert any(r.path == '/v1/tasks/work-42/steps/move/approval' and r.status == 200 for r in api.requests)
    api.publish(examples['corrected'])
    browser(Path(__file__).with_suffix('.mjs'), api)
    assert any(r.path == '/v1/proposals/p42' and r.status == 200 for r in api.requests)
    assert any(r.path == '/v1/tasks/work-42/steps/move/approval' and r.status == 409 for r in api.requests)
    assert all(r.method == 'GET' for r in api.requests)
    print('Read-only S03: no submitted responses')
