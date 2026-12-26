// Real-browser check that a staff case is never left on screen in doubt, on the SQLite stand-in.
// Run from the repository root:  node qa/session_007/cover_rehearsal.mjs <evidence folder>
// It waits through the real two-minute limit and takes about five minutes.
// It starts its own API (port 18107) and Vite (port 15187), and stops both at the end.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";
import { createServer } from "../../frontend/node_modules/vite/dist/node/index.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:15187";
const password = `Fictional-${randomBytes(12).toString("hex")}`;
const names = ["desk1", "desk2", "desk3", "desk4", "desk5"];
const results = [];

function record(check, passed, detail = "") {
  results.push({ check, outcome: passed ? "PASS" : "FAIL", detail });
  console.log(`${passed ? "PASS" : "FAIL"} ${check} ${detail}`);
}

const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  [
    "-B",
    "-m",
    "qa.session_005.serve_standin",
    "--port",
    "18107",
    "--origin",
    origin,
    "--staff-password-env",
    "STANDIN_STAFF_PASSWORD",
    ...names.flatMap((name) => ["--staff", `juniper:${name}@example.com`]),
  ],
  { cwd: root, env: { ...process.env, STANDIN_STAFF_PASSWORD: password } },
);
api.stderr.on("data", (chunk) => process.stderr.write(chunk));
const exited = new Promise((done) => api.on("exit", done));
await new Promise((ready, failed) => {
  createInterface({ input: api.stdout }).once("line", ready);
  exited.then(() => failed(new Error("The stand-in stopped early")));
});

process.env.M1_API_PROXY_TARGET = "http://127.0.0.1:18107";
const vite = await createServer({
  root: resolve(root, "frontend"),
  configFile: resolve(root, "frontend/vite.config.ts"),
  logLevel: "silent",
  server: { host: "127.0.0.1", port: 15187, strictPort: true },
});

async function createCases(browser, count) {
  const page = await (await browser.newContext()).newPage();
  await page.goto(`${origin}/juniper/register`);
  await page.getByLabel("Display name", { exact: true }).fill("Tester");
  await page.getByLabel("Email", { exact: true }).fill("tester@example.com");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL((url) => !url.pathname.endsWith("/register"));
  for (let index = 0; index < count; index += 1) {
    await page.goto(`${origin}/juniper/support`);
    await page
      .getByRole("button", { name: "Start a conversation", exact: true })
      .click();
    await page.getByRole("group", { name: "Example questions" }).waitFor();
    await page.getByText("Starting…").waitFor({ state: "detached" });
    await page
      .getByRole("textbox", { name: "Your message" })
      .fill("I want to speak to a human");
    await page
      .getByRole("button", { name: "Send message", exact: true })
      .click();
    await page.getByText("Automated assistant").first().waitFor();
  }
}

async function signIn(page, name) {
  await page.getByLabel("Staff email").fill(`${name}@example.com`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in to staff desk" }).click();
  await page.getByText(`Signed in as Simulation staff (${name})`).waitFor();
}

// Opens a desk with its own case and unsent text.
async function desk(browser, name, width = 1280) {
  const context = await browser.newContext({
    viewport: { width, height: 900 },
  });
  const page = await context.newPage();
  const state = { confirmed: 0 };
  page.on("response", async (response) => {
    if (response.url().endsWith("/staff/session") && response.status() === 200)
      state.confirmed = Date.now();
  });
  await page.goto(`${origin}/juniper/staff/support`);
  await signIn(page, name);
  state.confirmed = Date.now();
  await page.getByRole("button", { name: "Claim case" }).first().click();
  const heading = page.locator("#staff-case-heading", { hasText: "ESC-" });
  await heading.waitFor();
  await page.getByLabel("Reply to customer").fill("Unsent text");
  return { context, page, state, heading };
}

const ended = /Your staff session has ended/;
const hiddenText = /Cases are hidden until we can confirm/;
const anyCaseVisible = async (item) =>
  (await item.heading.isVisible()) ||
  (await item.page.getByLabel("Reply to customer").isVisible()) ||
  (await item.page
    .getByRole("heading", { name: "Cases", exact: true })
    .isVisible());

async function outage(item, name, returnsAs) {
  const block = (route) => route.abort();
  await item.page.route("**/staff/**", block);
  await item.page
    .getByText(/cannot confirm that you are still signed in/)
    .waitFor({ timeout: 70_000 });
  record(
    `${name}: a warning appears at the first failed check, and the case is still open`,
    await item.heading.isVisible(),
  );
  record(
    `${name}: the warning is in view while staff type further down the page`,
    await item.page
      .getByText(/cannot confirm that you are still signed in/)
      .evaluate((element) => {
        const { top, bottom } = element.getBoundingClientRect();
        return (
          window.scrollY > 0 &&
          top >= 0 &&
          bottom <= window.innerHeight &&
          element.contains(
            document.elementFromPoint(
              window.innerWidth / 2,
              (top + bottom) / 2,
            ),
          )
        );
      }),
  );
  await item.page.screenshot({
    path: resolve(evidence, `${name}_warning.png`),
  });
  await item.page.getByText(hiddenText).waitFor({ timeout: 130_000 });
  const seconds = (Date.now() - item.state.confirmed) / 1000;
  record(
    `${name}: case, list and text are hidden within two minutes`,
    seconds <= 120.5 && !(await anyCaseVisible(item)),
    `${seconds.toFixed(1)} s after the last confirmation`,
  );
  await item.page.screenshot({ path: resolve(evidence, `${name}_hidden.png`) });
  await item.page.keyboard.press("Tab");
  record(
    `${name}: the keyboard cannot reach the hidden desk`,
    await item.page.evaluate(
      () => !document.activeElement?.closest("[hidden]"),
    ),
  );

  if (returnsAs) {
    const other = await item.context.newPage();
    await other.goto(`${origin}/juniper/staff/support`);
    await other.getByRole("button", { name: "Sign out of staff desk" }).click();
    await signIn(other, returnsAs);
    await item.page.evaluate(() => {
      window.reappeared = false;
      const watch = () => {
        const heading = document.querySelector("#staff-case-heading");
        if (heading?.checkVisibility() && heading.textContent.includes("ESC-"))
          window.reappeared = true;
        requestAnimationFrame(watch);
      };
      watch();
    });
  }
  await item.page.unroute("**/staff/**", block);
  if (!returnsAs) {
    await item.heading.waitFor({ timeout: 10_000 });
    record(
      `${name}: the same person gets the case and unsent text back`,
      (await item.page.getByLabel("Reply to customer").inputValue()) ===
        "Unsent text",
    );
    return;
  }
  await item.page
    .getByText(`Signed in as Simulation staff (${returnsAs})`)
    .waitFor({ timeout: 10_000 });
  record(
    `${name}: ${returnsAs} never sees the hidden case or text`,
    !(await item.page.evaluate(() => window.reappeared)) &&
      (await item.page.getByLabel("Reply to customer").count()) === 0,
  );
}

async function refused(item, name) {
  await item.page.route("**/staff/session", (route) =>
    route.fulfill({
      status: 401,
      json: { error: { code: "AUTH_REQUIRED", message: "Sign in." } },
    }),
  );
  await item.page.getByText(ended).waitFor({ timeout: 70_000 });
  record(
    `${name}: a refused account check removes the case without a click`,
    !(await anyCaseVisible(item)) &&
      (await item.page.getByLabel("Staff email").isVisible()),
  );
}

async function unanswered(item, name) {
  let waiting = 0;
  await item.page.route(
    "**/staff/session",
    () => {
      waiting += 1;
    },
    { times: 1 },
  );
  while (!waiting) await item.page.waitForTimeout(500);
  const started = Date.now();
  await item.context.clearCookies();
  await item.page.getByText(ended).waitFor({ timeout: 60_000 });
  record(
    `${name}: one unanswered check does not stop later checks`,
    !(await anyCaseVisible(item)),
    `${((Date.now() - started) / 1000).toFixed(1)} s after the unanswered check`,
  );
}

let browser;
try {
  await vite.listen();
  browser = await chromium.launch({ channel: "msedge", headless: true });
  await createCases(browser, 5);
  // One at a time, because two desks cannot claim the same case.
  const first = await desk(browser, "desk1", 390);
  const second = await desk(browser, "desk2");
  const third = await desk(browser, "desk3");
  const fourth = await desk(browser, "desk4");
  const outcomes = await Promise.allSettled([
    outage(first, "desk1", null),
    outage(second, "desk2", "desk5"),
    refused(third, "desk3"),
    unanswered(fourth, "desk4"),
  ]);
  for (const item of outcomes)
    if (item.status === "rejected")
      record("a check stopped early", false, String(item.reason));
} finally {
  await browser?.close();
  await vite.close();
  api.stdin.write("quit\n");
  await exited;
  await writeFile(
    resolve(evidence, "cover_rehearsal_results.json"),
    JSON.stringify(results, null, 2),
  );
}
const failed = results.filter((item) => item.outcome !== "PASS");
console.log(
  `${results.length - failed.length} of ${results.length} checks passed`,
);
process.exit(failed.length ? 1 : 0);
