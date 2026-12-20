import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {exercise} from './browser.mjs';

await exercise(async (page, origin) => {
  await page.goto(origin + '/?proposal=p42');
  const row = page.getByRole('button', {name: /종료 시각 확인 필요/});
  await row.waitFor();
  // An independent client closes the displayed revision before the keyboard open.
  const {H04, corrected} = JSON.parse(readFileSync('../../contracts/core/accepted.json'));
  const response = await page.request.post(origin + '/v1/proposals/p42/responses', {data: {
    ...H04, response: 'reject_once', proposal_revision: corrected.proposal_revision,
  }});
  assert.equal(response.status(), 200);
  await row.press('Enter');
  const failure = page.getByRole('alert').filter({hasText: /이전 판본은 사용할 수 없어요/});
  await failure.waitFor();
  assert.ok(await failure.evaluate(element => document.activeElement === element));
  assert.ok(await page.getByRole('button', {name: '수정 요청'}).isHidden());
});
