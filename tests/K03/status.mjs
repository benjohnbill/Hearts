import assert from 'node:assert/strict';
import {exercise} from './browser.mjs';

await exercise(async (page, origin) => {
  page.setDefaultTimeout(15000);
  const target = `${origin}/v1/tasks/resume-a/steps/read-state`;
  const status = `${origin}/?task=resume-a&step=read-state#status`;
  for (const session of [null, 'invalid', 'authorized-fixture']) {
    if (session) {
      await page.context().addCookies([{name: 'hearts_session', value: session, url: origin,
        httpOnly: true, sameSite: 'Strict'}]);
    }
    const [response] = await Promise.all([
      page.waitForResponse(target),
      session ? page.reload() : page.goto(status),
    ]);
    assert.equal(response.request().headers()['x-device-session'], undefined);
    assert.equal(response.status(), session === 'authorized-fixture' ? 200 : 403);
  }
  await page.getByText('needs-proof', {exact: true}).waitFor();
  const both = await page.request.get(target, {headers: {'X-Device-Session': 'fixture-header'}});
  assert.equal(both.status(), 200);
  const body = await both.json();
  assert.equal(body.device_session, 'web-1');
  assert.doesNotMatch(JSON.stringify(body), /authorized-fixture|fixture-header/);
  for (const credential of ['other', 'fixture-other', body.device_session]) {
    const conflict = await page.request.get(target, {headers: {'X-Device-Session': credential}});
    assert.equal(conflict.status(), 403);
  }
  assert.equal(body.state_revision, 4);
  console.log(`Status proof: ${status} -> ${both.status()}; revision ${body.state_revision}; needs-proof`);
});
