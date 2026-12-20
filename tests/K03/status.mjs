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
  const conflict = await page.request.get(target, {headers: {'X-Device-Session': 'other'}});
  assert.equal(conflict.status(), 403);
});
