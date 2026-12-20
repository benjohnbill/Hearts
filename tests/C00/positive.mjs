import assert from 'node:assert/strict';
import {exercise} from './browser.mjs';

await exercise(async (page, origin) => {
  await page.goto(origin + '/?proposal=p42&task=work-42&step=move');
  const status = page.getByRole('link', {name: '진행 상황'});
  await status.press('Enter');
  await page.getByText('결과 확인 중', {exact: true}).waitFor();
  await page.getByText('요청 전송', {exact: true}).waitFor();
  assert.equal(await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone), 'Asia/Seoul');
  await page.getByText(/11:05/).waitFor();
  const simulation = page.getByText(/합성 예제.*실제.*아니/);
  await simulation.waitFor();
  await page.screenshot({path: process.env.HEARTS_FIXTURE + '/status.png'});
  await page.getByRole('link', {name: '결정할 일'}).press('Enter');
  const row = page.getByRole('button', {name: /종료 시각 확인 필요/});
  await row.press('Enter');
  const detail = page.getByRole('region', {name: '일정 시간 변경'});
  await detail.getByText('종료 시각은 언제인가요?').waitFor();
  const text = await detail.innerText();
  for (const value of ['14:00', '15:00', '17:00', '미정', '새 승인이 필요해요', 'mail-3',
                       'demo-calendar/cal-42', 'demo-personal', '참석자 알림 없음', '0원']) {
    assert.ok(text.includes(value), `Missing ${value}`);
  }
  assert.doesNotMatch(text, /18:00|16:00/);
  assert.ok((await row.boundingBox()).x < (await detail.boundingBox()).x);
  assert.ok(await simulation.isVisible());
  await page.screenshot({path: process.env.HEARTS_FIXTURE + '/desktop.png'});

  await page.setViewportSize({width: 375, height: 812});
  await page.addInitScript(() => { delete globalThis.Temporal; });
  await page.reload();
  assert.equal(await page.evaluate(() => typeof globalThis.Temporal), 'undefined');
  await row.waitFor();
  assert.ok(await detail.isHidden());
  assert.ok(await simulation.isVisible());
  await page.screenshot({path: process.env.HEARTS_FIXTURE + '/narrow-list.png'});
  await row.press('Enter');
  await detail.waitFor();
  assert.ok(await row.isHidden());
  assert.ok(await simulation.isVisible());
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({path: process.env.HEARTS_FIXTURE + '/narrow.png', fullPage: true});
  await page.getByRole('button', {name: '목록으로'}).press('Enter');
  await row.waitFor();
  assert.ok(await row.evaluate(element => document.activeElement === element));
  await row.press('Enter');
  const end = page.getByLabel('종료 시각은 언제인가요? Asia/Seoul', {exact: true});
  assert.equal(await end.inputValue(), '');
  await end.fill('2027-01-12T17:35');
  // Native date/time fields have separate keyboard stops.
  for (let n = 0; n < 9 && await end.evaluate(element => document.activeElement === element); n++) {
    await page.keyboard.press('Tab');
  }
  const send = page.getByRole('button', {name: '수정 요청'});
  assert.ok(await send.evaluate(element => document.activeElement === element));
  const response = page.waitForRequest(request => request.method() === 'POST');
  await page.keyboard.press('Enter');
  const body = (await response).postDataJSON();
  assert.equal(body.response, 'edit');
  assert.equal(body.proposal_revision, 2);
  assert.equal(body.correction.end, '2027-01-12T17:35:00+09:00');
  await page.getByRole('status').filter({hasText: /수정 요청을 받았어요/}).waitFor();
  assert.doesNotMatch(await page.locator('main').innerText(), /변경 완료|승인 완료/);
});
