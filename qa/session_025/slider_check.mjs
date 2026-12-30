// Uses the product slideshow of both shops in a real browser (Edge) on the SQLite stand-in.
// Build the website first. Run from the repository root:  node qa/session_025/slider_check.mjs <evidence folder>
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";
import { preview } from "../../frontend/node_modules/vite/dist/node/index.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:15243";
const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  ["-B", "-m", "qa.session_005.serve_standin", "--port", "18127", "--origin", origin],
  { cwd: root },
);
api.stderr.on("data", (chunk) => process.stderr.write(chunk));
const lines = createInterface({ input: api.stdout })[Symbol.asyncIterator]();
const results = [];
const check = (name, ok) => {
  results.push({ name, ok: Boolean(ok) });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}`);
};
const DESKTOP = { width: 1280, height: 800 };
const shown = (page) => page.locator("[aria-current] .slider-name").innerText();
const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
let browser;
let site;
try {
  await lines.next();
  site = await preview({
    root: resolve(root, "frontend"), configFile: false, logLevel: "error",
    preview: { host: "127.0.0.1", port: 15243, strictPort: true, proxy: { "/api": "http://127.0.0.1:18127" } },
  });
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const errors = [];
  async function visit(path, options) {
    const page = await (await browser.newContext({ viewport: DESKTOP, ...options })).newPage();
    page.setDefaultTimeout(15000);
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error" || /WebGL/.test(message.text())) errors.push(message.text());
    });
    await page.goto(origin + path);
    await page.locator(".slider-picks").waitFor();
    // The person comes first on the page, so a visitor scrolls to the slideshow.
    await page.locator(".slider").evaluate((slider) => slider.scrollIntoView({ block: "start", behavior: "instant" }));
    return page;
  }
  await Promise.all([
    (async () => {
      const page = await visit("/juniper");
      check("starts with the crossbody bag", (await shown(page)) === "Crossbody bag");
      await page.locator("[aria-current] .slider-name", { hasText: "Wireless mouse" }).waitFor();
      check("moves on by itself", true);
      await page.getByRole("button", { name: "Pause the slideshow" }).click();
      await page.mouse.move(5, 5);
      await page.waitForTimeout(7500);
      check("pause stops it", (await shown(page)) === "Wireless mouse");
      await page.screenshot({ path: resolve(evidence, "juniper_second.png") });
      const box = await page.locator(".slider-stage").boundingBox();
      const y = box.y + box.height * 0.48;
      const x = box.x + box.width * 0.67;
      await page.mouse.move(x, y);
      await page.mouse.down();
      await page.mouse.move(x - 260, y, { steps: 10 });
      await page.mouse.up();
      check("dragging left shows the next product", (await shown(page)) === "Reusable water bottle");
      await page.waitForTimeout(2000);
      const peek = page.locator(".slider-pictures img").first();
      const next = await peek.boundingBox();
      check("the next product waits at the side", next.x > x && next.x < DESKTOP.width);
      await page.mouse.click(next.x + next.width / 2, next.y + next.height / 2);
      check("clicking it brings it in", (await shown(page)) === "Crossbody bag");
      await page.getByRole("button", { name: "Next product" }).focus();
      await page.keyboard.press("ArrowLeft");
      check("arrow keys work", (await shown(page)) === "Reusable water bottle");
      await page.getByRole("link", { name: "View Reusable water bottle" }).click();
      await page.getByRole("heading", { level: 1, name: "Reusable water bottle" }).waitFor();
      check("the button opens the product", /\/juniper\/products\//.test(page.url()));
      for (let visits = 0; visits < 18; visits += 1) {
        await page.getByRole("link", { name: "Home" }).first().click();
        await page.locator(".slider-picks").waitFor();
        await page.getByRole("link", { name: "Shop all" }).first().click();
        await page.locator(".catalogue-toolbar").waitFor();
      }
      check("leaving the page removes the drawing", (await page.locator("canvas").count()) === 0);
      await page.getByRole("link", { name: "Home" }).first().click();
      await page.locator(".slider-picks").waitFor();
      check("after 18 returns the silk still works", await page.locator("canvas").evaluate((canvas) => !canvas.getContext("webgl")?.isContextLost()));
      await page.getByRole("link", { name: /^View / }).first().focus();
      await page.keyboard.press("ArrowRight");
      check("the arrow keys keep the focus in the slideshow", await page.evaluate(() => Boolean(document.activeElement.closest(".slider-picks"))));
    })(),
    (async () => {
      for (const shop of ["juniper", "harbor"]) {
        const page = await visit(`/${shop}`);
        await page.waitForTimeout(2500);
        check(`${shop} desktop has no sideways scrolling`, (await overflow(page)) <= 0);
        await page.screenshot({ path: resolve(evidence, `${shop}_desktop.png`) });
        await page.context().close();
      }
      const page = await visit("/harbor", { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
      check("phone has no sideways scrolling", (await overflow(page)) <= 0);
      const session = await page.context().newCDPSession(page);
      const at = await page.locator(".slider-stage").boundingBox();
      const touch = (type, x) => session.send("Input.dispatchTouchEvent", {
        type, touchPoints: type === "touchEnd" ? [] : [{ x, y: at.y + at.height * 0.7 }],
      });
      await touch("touchStart", 300);
      for (const x of [260, 210, 150, 100]) await touch("touchMove", x);
      await touch("touchEnd");
      check("a finger swipe shows the next product", (await shown(page)) === "Bluetooth speaker");
      await page.waitForTimeout(2500);
      await page.screenshot({ path: resolve(evidence, "harbor_phone.png"), fullPage: true });
      await page.setViewportSize({ width: 320, height: 700 });
      check("320 px phone has no sideways scrolling", (await overflow(page)) <= 0);
    })(),
    (async () => {
      const page = await visit("/harbor", { reducedMotion: "reduce" });
      await page.waitForTimeout(7500);
      check("reduced motion: stays on the first product", (await shown(page)) === "Everyday backpack");
      await page.getByRole("button", { name: "Next product" }).click();
      check("reduced motion: arrows still work", (await shown(page)) === "Bluetooth speaker");
      const plain = await browser.newContext({ viewport: DESKTOP });
      await plain.addInitScript(() => { HTMLCanvasElement.prototype.getContext = () => null; });
      const bare = await plain.newPage();
      bare.on("pageerror", (error) => errors.push(error.message));
      await bare.goto(`${origin}/juniper`);
      await bare.locator(".slider-picks").waitFor();
      await bare.getByRole("button", { name: "Pause the slideshow" }).click();
      await bare.getByRole("button", { name: "Next product" }).click();
      check("without WebGL the slideshow still works", (await shown(bare)) === "Wireless mouse");
      await bare.screenshot({ path: resolve(evidence, "juniper_without_webgl.png") });
    })(),
  ]);
  check(`no page errors ${errors.join(" | ")}`, errors.length === 0);
} finally {
  await browser?.close();
  await site?.close();
  api.kill();
  await writeFile(resolve(evidence, "slider_check.json"), JSON.stringify(results, null, 2));
}
assert.ok(results.length && results.every(({ ok }) => ok), "a slideshow check failed");
