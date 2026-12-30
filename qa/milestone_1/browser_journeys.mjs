import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';
import { chromium } from '../../frontend/node_modules/playwright/index.mjs';
import { createServer } from '../../frontend/node_modules/vite/dist/node/index.js';

const folder = dirname(fileURLToPath(import.meta.url));
const root = resolve(folder, '../..');
const evidence = resolve(folder, 'evidence');
const screenshots = resolve(evidence, 'screenshots');
const origin = 'http://127.0.0.1:15173';
const apiBase = `${origin}/api/v1/merchants/juniper`;
const sneakers = '71c0604e-96a4-552f-9b48-520e0cfa02d4';
const mouse = 'c353a62a-4013-5b19-8480-48f85889545a';
const errors = [];
const results = [];
const contexts = [];
await mkdir(screenshots, { recursive: true });
process.env.M1_API_PROXY_TARGET = 'http://127.0.0.1:18001';
const vite = await createServer({
  root: resolve(root, 'frontend'),
  configFile: resolve(root, 'frontend/vite.config.ts'),
  logLevel: 'error',
  server: { host: '127.0.0.1', port: 15173, strictPort: true },
});
let browser;

async function pageContext() {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
  });
  contexts.push(context);
  const page = await context.newPage();
  page.on('pageerror', (error) => errors.push(error.message));
  return page;
}

async function register(page, label) {
  const email = `browser-${randomUUID()}@example.com`;
  await page.goto(`${origin}/juniper/register`);
  await page.getByLabel('Display name', { exact: true }).fill(label);
  await page.getByLabel('Email', { exact: true }).fill(email);
  await page
    .getByLabel('Password', { exact: true })
    .fill('Fictional-browser-passphrase-784!');
  await page
    .getByRole('button', { name: 'Create account', exact: true })
    .click();
  await page.waitForURL('**/juniper/account');
  await page.getByRole('heading', { name: `Hello, ${label}.` }).waitFor();
  const session = await page.request.get(`${apiBase}/session`);
  assert.equal(session.status(), 200);
  return { email, ...(await session.json()).user };
}

async function addAndReview(page, product, size) {
  await page.goto(`${origin}/juniper/products/${product}`);
  await page
    .getByRole('button', { name: 'Add to cart', exact: true })
    .waitFor();
  if (size) await page.getByRole('radio', { name: new RegExp(size) }).check();
  await page.getByRole('button', { name: 'Add to cart', exact: true }).click();
  await page.getByRole('link', { name: 'View cart →', exact: true }).click();
  await page.getByRole('link', { name: /Continue to checkout/ }).waitFor();
  await page.getByRole('link', { name: /Continue to checkout/ }).click();
  await page
    .getByRole('button', { name: 'Place order', exact: true })
    .waitFor();
}

async function pay(page, outcome) {
  // The shop has no payment choice, so the request itself asks for a declined payment.
  if (outcome === 'failure')
    await page.route(
      '**/checkouts',
      (route) =>
        route.continue({
          postData: {
            ...route.request().postDataJSON(),
            simulation_outcome: 'failure',
          },
        }),
      { times: 1 },
    );
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url() === `${apiBase}/checkouts` &&
      response.request().method() === 'POST',
  );
  await page
    .getByRole('button', { name: 'Place order', exact: true })
    .click();
  const response = await responsePromise;
  return {
    response,
    result: await response.json(),
    request: response.request(),
  };
}

try {
  await vite.listen();
  browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await pageContext();
  await page.goto(origin);
  await page.getByRole('heading', { name: /everyday favourites/ }).waitFor();
  await page.screenshot({
    path: resolve(screenshots, '01_merchant_selection.png'),
    fullPage: true,
  });
  await page.keyboard.press('Tab');
  assert.ok(
    await page.evaluate(() =>
      ['A', 'BUTTON', 'INPUT', 'SELECT'].includes(
        document.activeElement.tagName,
      ),
    ),
  );
  await page.getByRole('link', { name: /Juniper General Demo/ }).click();
  await page.getByRole('heading', { name: /your kind of day/ }).waitFor();
  await page.screenshot({
    path: resolve(screenshots, '02_juniper_home.png'),
    fullPage: true,
  });

  const buyer = await register(page, 'Browser buyer');
  await page.goto(`${origin}/juniper/catalogue`);
  await page
    .getByRole('status')
    .filter({ hasText: /^9 products$/ })
    .waitFor();
  assert.equal(await page.locator('.product-card').count(), 9);
  assert.equal(await page.getByRole('img').count(), 9);
  await page
    .getByRole('combobox', { name: 'Category', exact: true })
    .selectOption('clothing');
  await page
    .getByRole('status')
    .filter({ hasText: /^2 products$/ })
    .waitFor();
  await page.getByLabel('Search products', { exact: true }).fill('sneakers');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page
    .getByRole('status')
    .filter({ hasText: /^1 product/ })
    .waitFor();
  assert.equal(await page.locator('.product-card').count(), 1);
  await page
    .getByRole('button', { name: 'Clear filters', exact: true })
    .click();
  await page
    .getByRole('status')
    .filter({ hasText: /^9 products$/ })
    .waitFor();
  await page.screenshot({
    path: resolve(screenshots, '03_juniper_catalogue_desktop.png'),
    fullPage: true,
  });
  await page.goto(`${origin}/juniper/products/${sneakers}`);
  await page.getByRole('radio', { name: /EU42/ }).check();
  await page
    .getByRole('button', { name: 'Add to cart', exact: true })
    .waitFor();
  await page.screenshot({
    path: resolve(screenshots, '04_sneakers_eu42.png'),
    fullPage: true,
  });
  await page.getByRole('button', { name: 'Add to cart', exact: true }).click();
  await page.getByRole('link', { name: 'View cart →', exact: true }).click();
  assert.equal(
    await page.getByLabel('Quantity for Everyday sneakers').inputValue(),
    '1',
  );
  await page.screenshot({
    path: resolve(screenshots, '05_cart_pair.png'),
    fullPage: true,
  });
  await page.getByRole('link', { name: /Continue to checkout/ }).click();
  const success = await pay(page, 'success');
  assert.equal(success.response.status(), 200);
  assert.equal(success.result.status, 'succeeded');
  assert.equal(success.result.total_minor, 5900);
  await page
    .getByRole('heading', { name: 'Thank you for your order.', exact: true })
    .waitFor();
  await page.screenshot({
    path: resolve(screenshots, '06_confirmation.png'),
    fullPage: true,
  });
  await page
    .getByRole('link', { name: 'View your order', exact: true })
    .click();
  await page
    .getByRole('heading', { name: success.result.order_ref, exact: true })
    .waitFor();
  await page.screenshot({
    path: resolve(screenshots, '07_order_tracking.png'),
    fullPage: true,
  });
  results.push({
    journey: 1,
    status: 'PASS',
    browser:
      'Full UI registration, Juniper browse/filter, EU42 pair, cart, checkout, confirmation and order',
    customer_id: buyer.id,
    order_id: success.result.order_id,
  });

  const headers = success.request.headers();
  const duplicate = await page.request.post(`${apiBase}/checkouts`, {
    data: success.request.postDataJSON(),
    headers: {
      Origin: origin,
      'X-CSRF-Token': headers['x-csrf-token'],
      'Idempotency-Key': headers['idempotency-key'],
    },
  });
  assert.equal(duplicate.status(), 200);
  assert.deepEqual(await duplicate.json(), success.result);
  results.push({
    journey: 4,
    status: 'PASS',
    browser:
      'Replay of the actual UI checkout request with browser session cookies',
    order_id: success.result.order_id,
  });

  await addAndReview(page, sneakers, 'EU42');
  const failed = await pay(page, 'failure');
  assert.equal(failed.response.status(), 200);
  assert.equal(failed.result.status, 'failed');
  assert.equal(failed.result.order_id, null);
  await page
    .getByText('No successful order was created and stock was not deducted.', {
      exact: false,
    })
    .waitFor();
  await page.screenshot({
    path: resolve(screenshots, '08_failed_payment.png'),
    fullPage: true,
  });
  results.push({
    journey: 2,
    status: 'PASS',
    browser: 'Full UI failed-payment journey',
    customer_id: buyer.id,
    operation_id: failed.result.operation_id,
  });

  const denied = await page.request.get(
    `${origin}/api/v1/merchants/harbor/cart`,
  );
  assert.ok([401, 403, 404].includes(denied.status()));
  const foreignOrder = await page.request.get(
    `${origin}/api/v1/merchants/harbor/orders/${success.result.order_id}`,
  );
  assert.ok([401, 403, 404].includes(foreignOrder.status()));
  results.push({
    journey: 3,
    status: 'PASS',
    browser: 'Actual cross-merchant requests using the Juniper browser session',
    cart_status: denied.status(),
    order_status: foreignOrder.status(),
  });

  const first = await pageContext();
  const second = await pageContext();
  const racers = await Promise.all([
    register(first, 'Last-unit buyer one'),
    register(second, 'Last-unit buyer two'),
  ]);
  await Promise.all([addAndReview(first, mouse), addAndReview(second, mouse)]);
  const race = await Promise.all([
    pay(first, 'success'),
    pay(second, 'success'),
  ]);
  assert.deepEqual(
    race.map((attempt) => attempt.response.status()).sort(),
    [200, 409],
  );
  assert.equal(
    race.filter((attempt) => attempt.result.status === 'succeeded').length,
    1,
  );
  results.push({
    journey: 5,
    status: 'PASS',
    browser:
      'Two separate browser accounts, product/cart/checkout UI, simultaneous final purchase',
    customer_ids: racers.map((buyer) => buyer.id),
    statuses: race.map((attempt) => attempt.response.status()),
    winning_order_id: race.find(
      (attempt) => attempt.result.status === 'succeeded',
    ).result.order_id,
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${origin}/juniper/catalogue`);
  await page
    .getByRole('status')
    .filter({ hasText: /^9 products$/ })
    .waitFor();
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  );
  await page.screenshot({
    path: resolve(screenshots, '09_catalogue_mobile.png'),
    fullPage: true,
  });
  await page.goto(`${origin}/juniper/products/${sneakers}`);
  await page.getByRole('radio', { name: /EU42/ }).check();
  await page.getByRole('radio', { name: /EU42/ }).focus();
  await page.keyboard.press('ArrowRight');
  assert.ok(await page.getByRole('radio', { name: /EU43/ }).isChecked());
  const quantity = page.getByRole('spinbutton', {
    name: 'Quantity',
    exact: true,
  });
  await quantity.focus();
  await quantity.press('ArrowUp');
  assert.equal(await quantity.inputValue(), '2');
  await quantity.press('ArrowDown');
  const add = page.getByRole('button', { name: 'Add to cart', exact: true });
  await add.focus();
  assert.ok(
    await add.evaluate(
      (element) =>
        getComputedStyle(element).outlineStyle !== 'none' &&
        parseFloat(getComputedStyle(element).outlineWidth) >= 1,
    ),
  );
  await page.keyboard.press('Enter');
  await page.getByRole('link', { name: 'View cart →', exact: true }).waitFor();
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  );
  await page.goto(`${origin}/harbor/catalogue`);
  await page
    .getByRole('status')
    .filter({ hasText: /^9 products$/ })
    .waitFor();
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  );
  await page.screenshot({
    path: resolve(screenshots, '10_harbor_mobile.png'),
    fullPage: true,
  });
  assert.equal(await page.getByRole('img').count(), 9);
  assert.deepEqual(errors, []);
  const report = {
    status: 'PASS',
    browser: `Installed Microsoft Edge ${browser.version()} controlled by Playwright`,
    journeys: results.sort((a, b) => a.journey - b.journey),
    viewport_checks: ['1440x1000', '390x844'],
    keyboard_checks: [
      'Tab reaches an interactive element',
      'Radio ArrowRight selects EU43',
      'Quantity ArrowUp/ArrowDown changes values',
      'Visible button focus outline',
      'Enter adds selected variant',
    ],
    uncaught_page_errors: errors,
    screenshot_directory: 'qa/milestone_1/evidence/screenshots',
    limitation:
      'Keyboard/labels/layout and real journeys checked; not broad assistive-technology or WCAG certification.',
  };
  await writeFile(
    resolve(evidence, 'BROWSER_RESULTS.json'),
    `${JSON.stringify(report, null, 2)}\n`,
  );
  console.log(`QA_BROWSER_RESULT ${JSON.stringify(report)}`);
} finally {
  for (const context of contexts) await context.close();
  if (browser) await browser.close();
  await vite.close();
}
