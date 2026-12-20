import {chromium} from 'playwright-core';
import {preview} from 'vite';
import assert from 'node:assert/strict';

export async function exercise(test) {
  const server = await preview({preview: {host: '127.0.0.1', port: 0}});
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port;
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 800}, locale: 'ko-KR', timezoneId: 'Asia/Seoul'});
    page.setDefaultTimeout(3000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => {
      if (new URL(route.request().url()).origin === origin) return route.continue();
      errors.push('Non-local request');
      return route.abort();
    });
    await page.clock.setFixedTime(new Date(process.env.HEARTS_NOW));
    await test(page, origin);
    assert.deepEqual(errors, []);
    console.log('Chrome', browser.version(), 'local browser checks passed');
  } finally {
    await browser.close();
    await server.close();
  }
}
