import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';
import { chromium } from '../../frontend/node_modules/playwright/index.mjs';
import { createServer } from '../../frontend/node_modules/vite/dist/node/index.js';

const folder = dirname(fileURLToPath(import.meta.url));
const root = resolve(folder, '../..');
const evidence = resolve(folder, 'evidence');
const run = new Date().toISOString().replace(/[:.]/g, '-');
const screenshots = resolve(evidence, 'screenshots', run);
const live = process.argv.includes('--public-only');
const origin = live ? 'http://127.0.0.1:5173' : 'http://127.0.0.1:15175';
const assets = JSON.parse(await readFile(resolve(root, 'data/manifests/CAT_G4_ASSET_MANIFEST_2026-11-15.json'), 'utf8')).assets;
const merchants = [ ['juniper', '291b4e27-a340-52de-9ae9-c70fe5213928'], ['harbor', '8e8b01e0-745d-5968-be27-97166650ea7d'] ];
const report = { status: 'RUNNING', execution_mode: live ? 'read_only_existing_dev' : 'isolated_test_database', inspected_subjects: [], purchases: [], screenshots: [], console_errors: [], page_errors: [], broken_images: [], request_failures: [], http_errors: [] };
await mkdir(screenshots, { recursive: true });
let vite;
let browser;

async function shot(page, name) {
  const path = resolve(screenshots, name + '.png');
  await page.screenshot({ path, fullPage: true });
  report.screenshots.push(path.replaceAll('\\', '/').slice(root.length + 1));
}

async function imageMatches(locator, expected) {
  await locator.waitFor({ state: 'visible' });
  assert.equal(await locator.count(), 1);
  await locator.scrollIntoViewIfNeeded();
  await locator.evaluate(async (image) => { await image.decode(); });
  assert.equal(await locator.getAttribute('src'), expected);
  assert.equal(await locator.evaluate((image) => image.complete && image.naturalWidth === 1254 && image.naturalHeight === 1254), true);
}

async function noBrokenImages(page) {
  const broken = await page.locator('img').evaluateAll((images) => images.filter((image) => !image.complete || image.naturalWidth === 0).map((image) => image.src));
  report.broken_images.push(...broken);
  assert.deepEqual(broken, []);
}

try {
  if (!live) {
    process.env.M1_API_PROXY_TARGET = 'http://127.0.0.1:18003';
    vite = await createServer({ root: resolve(root, 'frontend'), configFile: resolve(root, 'frontend/vite.config.ts'), logLevel: 'error', server: { host: '127.0.0.1', port: 15175, strictPort: true } });
    await vite.listen();
  }
  browser = await chromium.launch({ channel: 'msedge', headless: true });
  for (const [slug, merchantId] of merchants) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();
    page.on('pageerror', (error) => report.page_errors.push(error.message));
    page.on('console', (message) => { if (message.type() === 'error') report.console_errors.push({ text: message.text(), location: message.location() }); });
    page.on('response', (response) => { if (response.status() >= 400) report.http_errors.push({ url: response.url(), status: response.status() }); });
    page.on('requestfailed', (request) => { if (request.failure()?.errorText !== 'net::ERR_ABORTED') report.request_failures.push({ url: request.url(), error: request.failure()?.errorText }); });
    const base = `${origin}/api/v1/merchants/${slug}`;
    const products = (await (await page.request.get(`${base}/products`)).json()).items;
    assert.equal(products.length, 9);
    await page.goto(`${origin}/${slug}/catalogue`);
    await page.locator('.product-card').first().waitFor();
    assert.equal(await page.locator('.product-card').count(), 9);
    for (const product of products) {
      const card = page.locator('.product-card').filter({ has: page.getByRole('heading', { name: product.name, exact: true }) });
      assert.equal(await card.count(), 1);
      const asset = assets.find((row) => row.product_id === product.id && row.merchant_id === merchantId);
      if (asset) {
        assert.equal(product.image.subject_id, asset.subject_id);
        await imageMatches(card.locator('img'), `/api/v1/merchants/${slug}/images/${asset.subject_id}`);
      } else {
        assert.equal(product.image.status, 'placeholder');
        assert.equal(await card.locator('img').count(), 0);
      }
    }
    await noBrokenImages(page);
    await shot(page, `${slug}_catalogue_desktop`);
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    await shot(page, `${slug}_catalogue_mobile`);
    await page.setViewportSize({ width: 1440, height: 1000 });
    for (const asset of assets.filter((row) => row.merchant_id === merchantId)) {
      await page.goto(`${origin}/${slug}/products/${asset.product_id}`);
      await imageMatches(page.locator('.detail-visual img'), `/api/v1/merchants/${slug}/images/${asset.subject_id}`);
      await noBrokenImages(page);
      report.inspected_subjects.push(asset.subject_id);
      await shot(page, `${asset.subject_id}_detail`);
    }
    if (!live) {
      await page.goto(`${origin}/${slug}/register`);
      await page.getByLabel('Display name', { exact: true }).fill('Isolated image QA shopper');
      await page.getByLabel('Email', { exact: true }).fill(`image-qa-${randomUUID()}@example.com`);
      await page.getByLabel('Password', { exact: true }).fill('Fictional-isolated-image-passphrase!');
      await page.getByRole('button', { name: 'Create account', exact: true }).click();
      await page.waitForURL(`**/${slug}/account`);
      const target = assets.find((row) => row.subject_id === (slug === 'juniper' ? 'CATIMG-J01' : 'CATIMG-H05'));
      await page.goto(`${origin}/${slug}/products/${target.product_id}`);
      if (slug === 'juniper') await page.getByRole('radio', { name: /EU42/ }).check();
      await page.getByRole('button', { name: 'Add to cart', exact: true }).click();
      await page.getByRole('link', { name: /View cart/ }).click();
      const expected = `/api/v1/merchants/${slug}/images/${target.subject_id}`;
      await imageMatches(page.locator('.cart-item img'), expected);
      await shot(page, `${slug}_cart`);
      await page.getByRole('link', { name: /Continue to checkout/ }).click();
      const paid = page.waitForResponse((response) => response.url() === `${base}/checkouts` && response.request().method() === 'POST');
      await page.getByRole('button', { name: 'Place simulated order', exact: true }).click();
      const response = await paid;
      assert.equal(response.status(), 200);
      const purchase = await response.json();
      await page.getByRole('heading', { name: 'Thank you for your order.', exact: true }).waitFor();
      await page.goto(`${origin}/${slug}/orders/${purchase.order_id}`);
      await imageMatches(page.locator('.order-items img'), expected);
      await noBrokenImages(page);
      await shot(page, `${slug}_order_detail`);
      await page.goto(`${origin}/${slug}/orders`);
      await imageMatches(page.locator('.order-preview-images img'), expected);
      await shot(page, `${slug}_order_history`);
      report.purchases.push({ merchant_id: merchantId, subject_id: target.subject_id, ...purchase });
      if (slug === 'juniper') {
        const history = page.waitForResponse((response) => response.url() === `${base}/support/conversations` && response.request().method() === 'GET');
        await page.goto(`${origin}/${slug}/support`);
        assert.equal((await history).status(), 200);
        const start = page.getByRole('button', { name: 'Start a conversation', exact: true });
        await start.waitFor();
        await page.waitForFunction(() => [...document.querySelectorAll('button')].some((button) => button.textContent === 'Start a conversation' && !button.disabled));
        await start.click();
        await page.getByLabel('Your message', { exact: true }).fill('What is your returns policy?');
        await page.getByRole('button', { name: 'Send message', exact: true }).click();
        await page.getByText(/Its rules need owner confirmation/).waitFor();
        await page.getByText(/Saved for human review/).waitFor();
        await shot(page, 'juniper_support_draft_policy_inactive');
      }
    }
    await context.close();
  }
  assert.equal(new Set(report.inspected_subjects).size, 10);
  assert.deepEqual(report.page_errors, []);
  assert.deepEqual(report.console_errors, []);
  assert.deepEqual(report.request_failures, []);
  assert.deepEqual(report.http_errors, []);
  report.status = 'PASS';
  console.log(JSON.stringify({ status: report.status, subjects: report.inspected_subjects.length, purchases: report.purchases.length, screenshots: report.screenshots.length }));
} catch (error) {
  report.status = 'FAIL';
  report.failure = String(error.stack || error);
  throw error;
} finally {
  await writeFile(resolve(evidence, live ? 'LIVE_PUBLIC_BROWSER_RESULTS.json' : 'BROWSER_RESULTS.json'), JSON.stringify(report, null, 2));
  if (browser) await browser.close();
  if (vite) await vite.close();
}
