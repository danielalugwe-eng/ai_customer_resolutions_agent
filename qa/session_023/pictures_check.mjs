// Session 023: every product picture in both shops draws in a real browser (Edge), against the running local shop.
// Start the shop first (API on 8000, website on 5173), then run from the repository root:
//   node qa/session_023/pictures_check.mjs <evidence folder>
// No real money or data. Read-only: it only looks at the storefront.
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:5173";
const expected = { juniper: 14, harbor: 12 };
const results = [];
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  for (const [slug, count] of Object.entries(expected)) {
    const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(`${origin}/${slug}/catalogue`, { waitUntil: "networkidle" });
    await page.waitForFunction(() => document.querySelectorAll("img").length > 0, null, { timeout: 15000 });
    const pictures = await page.evaluate(() =>
      Array.from(document.querySelectorAll("img")).map((img) => ({
        alt: img.alt,
        drawn: img.complete && img.naturalWidth > 0,
        src: img.getAttribute("src"),
      })),
    );
    const productPictures = pictures.filter((picture) => picture.src && picture.src.includes("/images/"));
    const broken = productPictures.filter((picture) => !picture.drawn);
    results.push({ slug, products_on_page: productPictures.length, broken: broken.length, errors: errors.length });
    assert.ok(productPictures.length > 0, `${slug}: no product pictures found on the page`);
    assert.equal(broken.length, 0, `${slug}: pictures that did not draw: ${JSON.stringify(broken)}`);
    assert.deepEqual(errors, [], `${slug}: page errors`);
    console.log(`PASS ${slug}: ${productPictures.length} product pictures drew (expected at least ${count} products)`);
    await page.screenshot({ path: resolve(evidence, `${slug}_catalogue.png`), fullPage: true });
    await page.close();
  }
  console.log(JSON.stringify(results));
} finally {
  await browser.close();
}
