// node smoke.browser.mjs <url>: the map opened in headless Chromium (tests/test_browser.py). It fails
// on an error in the page, a request the server refused, no picture landing, or nothing drawn.
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright');   // a require: it finds a playwright installed globally too

const url = process.argv[2], problems = [];
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
page.on('console', (m) => m.type() === 'error' && problems.push(`console: ${m.text()}`));
page.on('response', (r) => r.status() >= 400 && problems.push(`${r.status()} ${r.url()}`));
let pictures = 0;
page.on('websocket', (ws) => ws.url().endsWith('/ws') && ws.on('framereceived', (f) => { if (typeof f.payload !== 'string') pictures++; }));
await page.goto(url);
await page.waitForTimeout(8000);
const drawn = await page.evaluate(() => {
  const c = document.querySelector('canvas[aria-hidden="true"]');
  if (!c?.width) return 0;
  const px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  let n = 0;
  for (let i = 3; i < px.length; i += 4) if (px[i] > 0) n++;
  return n;
});
await browser.close();
if (pictures < 5) problems.push(`${pictures} binary pictures landed in 8 s`);
if (drawn < 2000) problems.push(`the overlay drew ${drawn} pixels`);
console.log(`${pictures} pictures, ${drawn} pixels drawn`);
for (const p of problems) console.error('FAIL', p);
process.exitCode = problems.length ? 1 : 0;
