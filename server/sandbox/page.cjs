const { chromium } = require('/browser/playwright-core');
const { createInterface } = require('node:readline');
const { readFile } = require('node:fs/promises');

function downloadPath(name) {
  if (!name || name === '.' || name === '..' || name.includes('/') || name.includes('\\')) {
    throw new Error('invalid download name');
  }
  return '/tmp/downloads/' + name;
}

async function run() {
  const browser = await chromium.launch({ executablePath: '/browser/chrome', headless: true });
  const page = await browser.newPage({ serviceWorkers: 'block', acceptDownloads: true });
  page.setDefaultTimeout(3000);
  const input = createInterface({ input: process.stdin });
  for await (const line of input) {
    const { action, origin, html, selector } = JSON.parse(line);
    let value = null;
    switch (action) {
      case 'open':
        await page.context().route('**/*', route => {
          const request = route.request();
          if (request.method() === 'GET' && request.url() === origin + '/') {
            return route.fulfill({ contentType: 'text/html; charset=utf-8', body: html });
          }
          return route.abort('blockedbyclient');
        });
        await page.goto(origin);
        break;
      case 'click':
        await page.locator(selector).click();
        break;
      case 'text':
        value = await page.locator(selector).textContent();
        break;
      case 'download': {
        const [file] = await Promise.all([page.waitForEvent('download'), page.locator(selector).click()]);
        const name = file.suggestedFilename();
        const path = downloadPath(name);
        await file.saveAs(path);
        await file.delete();
        value = [name, (await readFile(path)).toString('base64')];
        break;
      }
      case 'saved':
        try {
          value = (await readFile(downloadPath(selector))).toString('base64');
        } catch (error) {
          if (error.code !== 'ENOENT') throw error;
        }
        break;
      case 'close':
        await browser.close();
        return;
      default:
        throw new Error('unsupported browser operation');
    }
    process.stdout.write(JSON.stringify({ value }) + '\n');
  }
  await browser.close();
}

run().catch(() => process.exit(1));
