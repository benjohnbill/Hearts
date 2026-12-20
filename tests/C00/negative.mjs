import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {exercise} from './browser.mjs';

await exercise(async (page, origin) => {
  await page.goto(origin + '/?proposal=p42');
  await page.getByText(/일정 쓰기 권한이 필요해요/).waitFor();
  assert.equal(await page.getByRole('button', {name: '승인'}).count(), 0);
  assert.doesNotMatch(await page.locator('main').innerText(), /변경 완료|승인 완료/);
  // K01 won't publish a contract it doesn't understand. Replay its rejected
  // wire example at the HTTP boundary, as if sent by a future server.
  const {unknown} = JSON.parse(readFileSync('../../contracts/core/rejected.json'));
  await page.route('**/v1/proposals/p42', route => route.fulfill({json: unknown}), {times: 1});
  await page.reload();
  await page.getByRole('alert').filter({hasText: /지원하지 않는/}).waitFor();
  assert.doesNotMatch(await page.locator('main').innerText(), /16:00|mail-2|일정 시간 변경/);

  await page.goto(origin + '/?task=work-42&step=move#status');
  await page.getByRole('button', {name: '승인 내역 확인'}).press('Enter');
  await page.getByRole('alert').filter({hasText: /이전 판본은 사용할 수 없어요/}).waitFor();
  assert.doesNotMatch(await page.locator('main').innerText(), /16:00|mail-2|승인 완료/);
  // A late, still time-valid H06 arrives after the receiver published the correction.
  const {H06} = JSON.parse(readFileSync('../../contracts/core/accepted.json'));
  await page.route('**/steps/move/approval', route => route.fulfill({json: H06}), {times: 1});
  await page.reload();
  await page.getByRole('button', {name: '승인 내역 확인'}).press('Enter');
  await page.getByRole('alert').filter({hasText: /이전 판본은 사용할 수 없어요/}).waitFor();
  assert.equal(await page.getByText('승인 대상').count(), 0);
});
