import {exercise} from './browser.mjs';

await exercise(async (page, origin) => {
  await page.addInitScript(() => { delete globalThis.Temporal; });
  // In New York the spring jump skips 02:30 and the autumn change repeats 01:30.
  for (const end of ['2027-03-14T02:30', '2027-11-07T01:30']) {
    await page.goto(origin + '/?proposal=p42');
    await page.getByLabel('종료 시각은 언제인가요? America/New_York', {exact: true}).fill(end);
    await page.getByRole('button', {name: '수정 요청'}).press('Enter');
    await page.getByRole('alert').filter({hasText: /존재하지 않거나 두 번/}).waitFor();
  }
});
