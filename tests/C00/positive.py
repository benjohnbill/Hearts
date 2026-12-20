from pathlib import Path

from browser import ClientAPI, authority, browser, examples, now

with ClientAPI(now, authority) as api:
    api.publish(examples['H07'])
    api.publish(examples['corrected'])
    browser(Path(__file__).with_suffix('.mjs'), api)
    assert any(r.path == '/v1/tasks/work-42/steps/move' and r.status == 200 for r in api.requests)
    assert any(r.path == '/v1/proposals/p42' and r.status == 200 for r in api.requests)
    submissions = [r for r in api.requests if r.method == 'POST']
    assert len(submissions) == 1
    assert submissions[0].path == '/v1/proposals/p42/responses'
    assert submissions[0].status == 200 and submissions[0].response_id
    print('H07 read; S03: one H04 correction, no approval')
