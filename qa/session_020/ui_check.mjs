// Real-browser check of the Session 020 interface work, on the SQLite stand-in.
// Run from the repository root:  node qa/session_020/ui_check.mjs <evidence folder>
// Starts its own stand-in API (port 18120) and Vite (port 15200) and stops both at the end.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";
import { createServer } from "../../frontend/node_modules/vite/dist/node/index.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:15200";
const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  ["-B", "-m", "qa.session_005.serve_standin", "--port", "18120", "--origin", origin],
  { cwd: root },
);
api.stderr.on("data", (chunk) => process.stderr.write(chunk));
await new Promise((done) => createInterface({ input: api.stdout }).once("line", done));
process.env.M1_API_PROXY_TARGET = "http://127.0.0.1:18120";
const vite = await createServer({
  root: resolve(root, "frontend"),
  configFile: resolve(root, "frontend/vite.config.ts"),
  logLevel: "error",
  server: { host: "127.0.0.1", port: 15200, strictPort: true },
});

const results = [];
function check(name, ok, detail = "") {
  results.push({ name, ok: Boolean(ok), detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail === "" ? "" : ` | ${detail}`}`);
}
const median = (list) => list.toSorted((a, b) => a - b)[Math.floor(list.length / 2)];

/** Records layout shifts, and the animations of every view transition. */
function watch() {
  window.shifts = [];
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries())
      if (!entry.hadRecentInput) window.shifts.push(entry.value);
  }).observe({ type: "layout-shift", buffered: true });
  window.asked = [];
  const ask = window.fetch;
  window.fetch = function (input, ...rest) {
    window.asked.push({ at: performance.now(), to: String(input) });
    return ask.call(this, input, ...rest);
  };
  window.transitions = [];
  const start = document.startViewTransition;
  document.startViewTransition = function (...input) {
    const transition = start.apply(this, input);
    const seen = { at: performance.now(), animations: [] };
    window.transitions.push(seen);
    transition.ready.then(
      () => {
        seen.animations = document
          .getAnimations()
          .filter((item) => item.effect.pseudoElement?.startsWith("::view-transition"))
          .map((item) => ({ on: item.effect.pseudoElement, name: item.animationName, ms: item.effect.getComputedTiming().endTime }));
      },
      (reason) => (seen.skipped = String(reason)),
    );
    transition.finished.then(() => (seen.finished = performance.now()));
    return transition;
  };
}

async function open(browser, reducedMotion, viewport) {
  const context = await browser.newContext({ viewport, reducedMotion });
  await context.addInitScript(watch);
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (item) => item.type() === "error" && errors.push(item.text()));
  return { context, page, errors };
}

/** Holds the answers for one address until released. The route stays, and lets later ones pass. */
async function hold(page, address) {
  let release;
  const held = new Promise((done) => (release = done));
  await page.route(address, async (route) => {
    await held;
    await route.continue();
  });
  return release;
}

async function loading(browser, tag, viewport) {
  const { context, page, errors } = await open(browser, "no-preference", viewport);
  for (const [name, path] of [["home", "/juniper"], ["catalogue", "/juniper/catalogue"]]) {
    const release = await hold(page, "**/api/v1/merchants/juniper/products?**");
    await page.goto(origin + path);
    await page.getByText(/Finding your everyday|Loading products/).first().waitFor({ state: "attached" });
    await page.waitForTimeout(300);
    await page.screenshot({ path: resolve(evidence, `${name}_loading_${tag}.png`) });
    if (name === "home") await page.locator(".collection-section").scrollIntoViewIfNeeded();
    await page.evaluate(() => window.shifts.splice(0));
    release();
    await page.locator(".product-card").first().waitFor();
    await page.waitForTimeout(500);
    const moved = await page.evaluate(() => window.shifts.reduce((sum, value) => sum + value, 0));
    check(`${tag}: ${name} products arrive without moving the page`, moved < 0.1, moved.toFixed(4));
  }
  check(`${tag}: loading has no page errors`, errors.length === 0, errors.join(" / "));
  await context.close();
}

async function product(browser, tag, reducedMotion, viewport) {
  const { context, page, errors } = await open(browser, reducedMotion, viewport);
  await page.goto(`${origin}/juniper/catalogue`);
  const card = page.locator(".product-card-link").nth(4);
  const name = await card.getByRole("heading").textContent();
  await card.scrollIntoViewIfNeeded();
  await card.locator("img").evaluate((image) => image.decode());
  const release = await hold(page, "**/api/v1/merchants/juniper/products/*");
  await page.evaluate(() => window.transitions.splice(0));
  await card.click();
  await page.waitForURL("**/products/*");
  await page.waitForTimeout(500);
  await page.screenshot({ path: resolve(evidence, `product_preview_${tag}.png`) });
  check(
    `${tag}: picture and name show before the server answers`,
    (await page.locator(".detail-visual img").isVisible()) &&
      (await page.locator(".detail-visual img").evaluate((image) => image.complete && image.naturalWidth > 0)) &&
      (await page.getByRole("heading", { level: 1, name }).isVisible()),
  );
  check(
    `${tag}: no price or stock is shown before the server answers`,
    (await page.locator(".detail-price, .product-details .stock").count()) === 0,
  );
  check(
    `${tag}: the new page starts at the top with the keyboard on it`,
    await page.evaluate(() => scrollY === 0 && document.activeElement?.id === "main-content"),
    await page.evaluate(() => `scrolled ${scrollY}, keyboard on ${document.activeElement?.id}`),
  );
  const seen = await page.evaluate(() => window.transitions.flatMap((item) => item.animations));
  const moving = seen.filter((item) => item.ms > 0);
  if (reducedMotion === "reduce")
    check(`${tag}: no transition moves`, moving.length === 0, JSON.stringify(moving));
  else {
    check(
      `${tag}: the picture moves from the card to the page`,
      moving.some((item) => item.on.startsWith("::view-transition-group(product-")),
      JSON.stringify(moving),
    );
    check(`${tag}: every movement ends within 300 ms`, moving.every((item) => item.ms < 300));
  }
  const picture = await page.locator(".detail-visual img").elementHandle();
  await page.evaluate(() => window.shifts.splice(0));
  release();
  await page.locator(".detail-price").waitFor();
  check(`${tag}: the picture is not loaded again`, await picture?.evaluate((node) => node.isConnected));
  await page.waitForTimeout(300);
  const moved = await page.evaluate(() => window.shifts.reduce((sum, value) => sum + value, 0));
  check(`${tag}: the details arrive without moving the page`, moved < 0.1, moved.toFixed(4));
  await page.screenshot({ path: resolve(evidence, `product_ready_${tag}.png`) });

  const again = await hold(page, "**/api/v1/merchants/juniper/products/*");
  await page.reload();
  await page.getByText("Taking a closer look…").waitFor();
  check(`${tag}: a reload shows no remembered picture or name`, (await page.locator(".product-detail-grid").count()) === 0);
  again();
  await page.locator(".detail-price").waitFor();
  await page.goBack();
  await page.locator(".product-card").first().waitFor();
  check(`${tag}: Back returns to the catalogue`, new URL(page.url()).pathname === "/juniper/catalogue");

  await page.route("**/api/v1/merchants/juniper/products/*", (route) =>
    route.fulfill({ status: 404, json: { error: { code: "not_found", message: "No such product." } } }),
  );
  await page.locator(".product-card-link").first().click();
  await page.getByRole("alert").waitFor();
  check(
    `${tag}: a product that is missing shows an error, not a preview`,
    (await page.locator(".product-detail-grid").count()) === 0,
  );
  const unexpected = errors.filter((text) => !/404|422/.test(text));
  check(`${tag}: product pages have no page errors`, unexpected.length === 0, unexpected.join(" / "));
  check(
    `${tag}: no sideways scrolling`,
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await context.close();
}

async function speed(browser) {
  const { context, page, errors } = await open(browser, "no-preference", { width: 1280, height: 900 });
  await page.goto(`${origin}/juniper/catalogue`);
  await page.locator(".product-card").first().waitFor();
  /** Milliseconds from a click until the next page asks the server for its data. */
  async function ask(link, address) {
    const clicked = await link.evaluate((node) => {
      const now = performance.now();
      window.asked.length = 0;
      node.click();
      return now;
    });
    await page.waitForTimeout(450);
    const asked = await page.evaluate(() => window.asked);
    return asked.find((item) => address.test(item.to)).at - clicked;
  }
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  const times = { page: [], product: [] };
  for (let round = 0; round < 7; round += 1) {
    times.page.push(await ask(nav.getByRole("link", { name: "Home" }), /products\?limit=4/));
    times.page.push(await ask(nav.getByRole("link", { name: "Shop all" }), /products\?search/));
    times.product.push(await ask(page.locator(".product-card-link").first(), /products\/[^?]+$/));
  }
  for (const [name, list] of Object.entries(times))
    check(
      `speed: a ${name} asks for its data within 100 ms of the click`,
      median(list) < 100,
      `median ${median(list).toFixed(0)} ms of ${list.length}, worst ${Math.max(...list).toFixed(0)} ms`,
    );

  // A click while the picture moves. Before that, for a few hundredths of a second, the
  // browser takes its picture of the page and drops clicks (SESSION_020/SESSION_RECORD.md).
  await nav.getByRole("link", { name: "Shop all" }).click();
  await page.locator(".product-card-link").first().click();
  await page.waitForFunction(() =>
    document.getAnimations().some((item) => item.effect.pseudoElement?.startsWith("::view-transition") && item.currentTime > 0),
  );
  await page.mouse.click(...(await centre(nav.getByRole("link", { name: "Home" }))));
  await page.waitForTimeout(500);
  check("speed: a click during a page change is not lost", new URL(page.url()).pathname === "/juniper", page.url());
  check("speed: no page errors", errors.length === 0, errors.join(" / "));
  await context.close();
}

async function centre(locator) {
  const box = await locator.boundingBox();
  return [box.x + box.width / 2, box.y + box.height / 2];
}

async function register(page) {
  await page.goto(`${origin}/juniper/register`);
  await page.getByLabel("Display name", { exact: true }).fill("Invented customer");
  await page.getByLabel("Email", { exact: true }).fill(`u-${randomUUID().slice(0, 12)}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill(`Fictional-${randomBytes(8).toString("hex")}!`);
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL("**/juniper/account");
}

/** Cards that rise, a cart line that leaves, the tick of an order, and the menu line. */
async function movement(browser, tag, reducedMotion) {
  const still = reducedMotion === "reduce";
  const { context, page, errors } = await open(browser, reducedMotion, { width: 1280, height: 620 });
  const names = [];
  await context.exposeBinding("moved", (_, name) => names.push(name));
  await context.addInitScript(() =>
    document.addEventListener("animationstart", (event) => window.moved(event.animationName), true),
  );
  await register(page);

  await page.getByRole("link", { name: "Shop all", exact: true }).first().click();
  const cards = page.locator(".product-card");
  await cards.first().waitFor();
  const looks = () => cards.evaluateAll((list) => list.map((card) => getComputedStyle(card)).map(({ opacity, transform }) => ({ opacity, transform })));
  const top = await looks();
  check(`${tag}: ${still ? "no card waits to rise" : "cards below the screen wait to rise"}`, (top.at(-1).transform === "none") === still, top.at(-1).transform);
  // A card can rest half on the screen, so a faded one would be hard to read.
  check(`${tag}: no card is ever faded`, top.every(({ opacity }) => opacity === "1"), top.map(({ opacity }) => opacity).join(" "));
  await page.emulateMedia({ media: "print" });
  const paper = await looks();
  check(`${tag}: printed cards are in their place`, paper.every(({ opacity, transform }) => opacity === "1" && transform === "none"), JSON.stringify(paper.at(-1)));
  await page.emulateMedia({ media: null });
  await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
  await page.waitForTimeout(150);
  const end = await looks();
  check(`${tag}: every card has risen at the end of the page`, end.every(({ transform }) => ["none", "matrix(1, 0, 0, 1, 0, 0)"].includes(transform)), end.map(({ transform }) => transform).join(" "));
  const line = (name) =>
    page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name }).evaluate((node) => getComputedStyle(node, "::after").transform);
  check(`${tag}: the menu line is under the current page only`, (await line("Shop all")) === "none" && (await line("Orders")).startsWith("matrix(0"));

  for (const index of [0, 1, 2]) {
    await page.goto(`${origin}/juniper/catalogue`);
    await cards.nth(index).getByRole("link").click();
    await page.getByRole("button", { name: /Add to cart/ }).click();
    await page.getByText("Added to your cart.").waitFor();
  }
  check(`${tag}: the cart message ${still ? "stays still" : "slides in"}`, names.includes("arrive") !== still);
  await page.getByRole("link", { name: "View cart →" }).click();
  const lines = page.locator(".cart-item");
  await lines.nth(2).waitFor();
  const kept = await lines.nth(1).getByRole("heading").textContent();
  await page.evaluate(() => {
    window.transitions.splice(0);
    window.ghosts = 0;
    // The three lines may only be usable again once the removed one is gone.
    new MutationObserver(() => {
      const list = [...document.querySelectorAll(".cart-item")];
      if (list.length === 3 && list.some((line) => line.querySelector("button.quiet-button:enabled"))) window.ghosts += 1;
    }).observe(document.querySelector("main"), { subtree: true, childList: true, attributeFilter: ["disabled"] });
  });
  await lines.first().getByRole("button", { name: /^Remove/ }).click();
  await lines.nth(2).waitFor({ state: "detached" });
  check(`${tag}: a removed line cannot be used again`, (await page.evaluate(() => window.ghosts)) === 0);
  await page.waitForTimeout(400);
  check(`${tag}: the right line is gone`, (await lines.count()) === 2 && (await lines.first().getByRole("heading").textContent()) === kept);
  const moving = (await page.evaluate(() => window.transitions.flatMap((item) => item.animations))).filter((item) => item.ms > 0);
  const leaving = moving.some((item) => item.name === "cart-leave");
  const gliding = moving.filter((item) => item.on.startsWith("::view-transition-group")).length;
  if (still) check(`${tag}: no cart line moves`, moving.length === 0, JSON.stringify(moving));
  else check(`${tag}: the line leaves and the two below glide`, leaving && gliding >= 2 && moving.every((item) => item.ms < 300), JSON.stringify(moving));

  await page.getByRole("link", { name: /Continue to checkout/ }).click();
  const order = page.getByRole("button", { name: "Place simulated order" });
  await order.waitFor();
  // One run ends on a small phone, where the thank-you is taller than the screen.
  if (!still) await page.setViewportSize({ width: 320, height: 568 });
  await order.click();
  await page.getByRole("heading", { name: "Thank you for your order." }).waitFor();
  await page.waitForTimeout(350);
  check(`${tag}: the tick of an order ${still ? "stays still" : "pops in"}`, names.includes("pop") !== still);
  check(
    `${tag}: the thank-you is on the screen`,
    await page.getByRole("heading", { name: "Thank you for your order." }).evaluate((node) => {
      const box = node.getBoundingClientRect();
      return box.top >= 0 && box.bottom <= innerHeight;
    }),
  );
  check(`${tag}: the keyboard is at the thank-you`, await page.evaluate(() => document.activeElement.matches(".confirmation h1")));
  if (still) check(`${tag}: nothing animated at all`, names.length === 0, names.join(" "));
  await page.screenshot({ path: resolve(evidence, `order_${tag}.png`) });
  check(`${tag}: no page errors`, errors.length === 0, errors.join(" / "));
  await context.close();
}

async function writing(browser, tag, viewport) {
  const { context, page, errors } = await open(browser, "no-preference", viewport);
  await register(page);
  await page.getByRole("link", { name: "Support", exact: true }).click();
  await page.getByRole("button", { name: "Start a conversation" }).click();
  const box = page.getByRole("textbox", { name: "Your message" });
  const height = () => box.evaluate((node) => node.offsetHeight);
  await box.waitFor();
  const empty = await height();
  await box.fill("A line of text\n".repeat(8));
  const some = await height();
  check(`${tag}: the message box grows with the text`, some > empty + 40, `${empty} px, then ${some} px`);
  check(`${tag}: eight lines fit without scrolling`, await box.evaluate((node) => node.scrollHeight <= node.clientHeight + 1));
  await page.screenshot({ path: resolve(evidence, `message_box_${tag}.png`) });
  await box.fill("A line of text\n".repeat(100));
  const full = await height();
  check(`${tag}: a very long text does not fill the screen`, full <= viewport.height / 2, `${full} px of ${viewport.height}`);
  await box.fill("");
  check(`${tag}: an empty box is small again`, (await height()) === empty);
  check(`${tag}: writing has no page errors`, errors.length === 0, errors.join(" / "));
  await context.close();
}

let browser;
try {
  await vite.listen();
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const desktop = { width: 1280, height: 900 };
  const phone = { width: 390, height: 844 };
  // Alone and first, because the other journeys would disturb its times.
  await speed(browser);
  // In two groups: nine browsers at once made this computer miss the waiting times.
  const journeys = [
    ...(await Promise.allSettled([
      product(browser, "motion", "no-preference", desktop),
      product(browser, "reduced", "reduce", desktop),
      product(browser, "phone", "no-preference", phone),
    ])),
    ...(await Promise.allSettled([
      loading(browser, "desktop", desktop),
      loading(browser, "phone", phone),
      movement(browser, "moving", "no-preference"),
      movement(browser, "still", "reduce"),
      writing(browser, "desktop", desktop),
      writing(browser, "phone", phone),
    ])),
  ];
  for (const item of journeys)
    if (item.status === "rejected") check("a journey finished", false, item.reason.stack);
} catch (error) {
  check("the run finished", false, error.stack);
} finally {
  await browser?.close();
  await vite.close();
  api.stdin.write("quit\n");
  await new Promise((done) => api.once("exit", done));
}
await writeFile(resolve(evidence, "ui_check.json"), JSON.stringify(results, null, 2) + "\n");
assert.ok(results.every((item) => item.ok), "some checks failed");
process.exit(0);
