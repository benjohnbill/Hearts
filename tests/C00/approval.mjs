import assert from 'node:assert/strict';
import {exercise} from './browser.mjs';

// S03 just before the correction: inspecting the original decision doesn't repeat it.
await exercise(async (page, origin) => {
  await page.goto(origin + '/?task=work-42&step=move#status');
  await page.getByRole('button', {name: '승인 내역 확인'}).press('Enter');
  await page.getByText('승인 대상').waitFor();
  const text = await page.locator('main').innerText();
  for (const value of ['demo-calendar/cal-42', '14:00', '15:00', '16:00', '17:00', 'mail-2']) {
    assert.ok(text.includes(value), `Missing ${value}`);
  }
});
