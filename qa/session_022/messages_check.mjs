// Customer messages and pretend emails in a real browser (Edge), on the SQLite stand-in. No real money or data.
// Run from the repository root:  node qa/session_022/messages_check.mjs <evidence folder>
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";
import { preview } from "../../frontend/node_modules/vite/dist/node/index.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:15220";
const password = `Fictional-${randomBytes(9).toString("hex")}`;
const people = ["ana", "manager", "ben"];
const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  [
    "-B", "-m", "qa.session_005.serve_standin", "--port", "18122", "--origin", origin,
    "--staff-password-env", "MESSAGES_CHECK_PASSWORD",
    ...people.flatMap((name) => ["--staff", `juniper:${name}@example.com`]),
  ],
  { cwd: root, env: { ...process.env, MESSAGES_CHECK_PASSWORD: password } },
);
api.stderr.on("data", (chunk) => process.stderr.write(chunk));
const lines = createInterface({ input: api.stdout })[Symbol.asyncIterator]();
await lines.next();
async function command(text) {
  api.stdin.write(text + "\n");
  const answer = JSON.parse((await lines.next()).value);
  assert.ok(answer.ok, JSON.stringify(answer));
}

const results = [];
function check(name, ok) {
  results.push({ name, ok: Boolean(ok) });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}`);
}

let browser;
let site;
try {
  await command("manager juniper manager@example.com");
  // The built website, because development mode sometimes refuses a sign-in at random.
  site = await preview({
    root: resolve(root, "frontend"),
    configFile: false,
    logLevel: "error",
    preview: {
      host: "127.0.0.1", port: 15220, strictPort: true,
      proxy: { "/api": "http://127.0.0.1:18122" },
    },
  });
  browser = await chromium.launch({ channel: "msedge", headless: true });

  const errors = [];
  const shopper = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  shopper.on("pageerror", (error) => errors.push(error.message));
  await shopper.goto(origin + "/juniper", { waitUntil: "networkidle" });
  const reference = await shopper.evaluate(async ({ password, email }) => {
    const base = "/api/v1/merchants/juniper";
    let token = (await (await fetch(base + "/auth/csrf")).json()).csrf_token;
    const send = async (method, path, body, extra = {}) => {
      const reply = await fetch(base + path, {
        method, body: JSON.stringify(body),
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token, ...extra },
      });
      if (!reply.ok) throw new Error(path + (await reply.text()));
      return reply.json();
    };
    token = (await send("POST", "/auth/register", { email, password, display_name: "Invented" })).csrf_token;
    await send("PUT", "/cart/items/63583809-6068-5623-89ef-7149c81cd981", { quantity: 1 });
    const cart = await (await fetch(base + "/cart")).json();
    const bought = await send("POST", "/checkouts",
      { cart_version: cart.version, simulation_outcome: "success" },
      { "Idempotency-Key": "messages-check-" + crypto.randomUUID() });
    return (await (await fetch(`${base}/orders/${bought.order_id}`)).json()).reference;
  }, { password, email: `c-${randomUUID().slice(0, 8)}@example.com` });

  const seen = (locator) => locator.waitFor({ timeout: 8000 }).then(() => true, () => false);
  const wide = (page) => page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  const bell = (count) => shopper.getByRole("link", { name: count ? `Messages, ${count} new` : "Messages", exact: true });

  await shopper.reload({ waitUntil: "networkidle" });
  check("the bell starts without a number", await seen(bell(0)));
  await command(`ship ${reference}`);
  await shopper.locator(".site-header").getByRole("link", { name: "Shop all" }).click();
  check("after shipping the bell shows 1", await seen(bell(1)));
  await command(`deliver ${reference}`);
  await shopper.locator(".site-header").getByRole("link", { name: "Orders" }).click();
  check("after delivery the bell shows 2", await seen(bell(2)));
  await shopper.locator(".site-header").screenshot({ path: resolve(evidence, "bell_desktop.png") });
  for (const width of [1100, 801, 390, 320]) {
    await shopper.setViewportSize({ width, height: 844 });
    check(`at ${width} pixels nothing sticks out sideways`, !(await wide(shopper)));
  }
  await shopper.setViewportSize({ width: 390, height: 844 });
  await shopper.locator(".site-header").screenshot({ path: resolve(evidence, "bell_phone.png") });
  await bell(2).focus();
  await shopper.keyboard.press("Enter");
  check("the keyboard opens the messages", await seen(shopper.getByRole("heading", { name: "Your order was delivered" })));
  check("both are marked New", (await shopper.locator(".message-list").getByText("New", { exact: true }).count()) === 2);
  check("the bell is cleared", await seen(bell(0)));
  check("the messages page fits a phone", !(await wide(shopper)));
  await shopper.screenshot({ path: resolve(evidence, "messages_phone.png"), fullPage: true });
  await shopper.reload({ waitUntil: "networkidle" });
  check("after a reload nothing is New", (await shopper.locator(".message-list").getByText("New", { exact: true }).count()) === 0);
  await shopper.getByRole("link", { name: "View the order" }).first().click();
  check("a message opens its order", await seen(shopper.getByText(reference).first()));

  const staff = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  staff.on("pageerror", (error) => errors.push(error.message));
  await staff.goto(origin + "/juniper/staff/support", { waitUntil: "networkidle" });
  await staff.getByLabel("Staff email").fill("ana@example.com");
  await staff.getByLabel("Password").fill(password);
  await staff.getByRole("button", { name: "Sign in to staff desk" }).click();
  await staff.getByRole("button", { name: "Open emails" }).click();
  check("staff see the pretend email", await seen(staff.getByRole("heading", { name: "Your order was delivered" })));
  check("the address is masked", (await staff.getByText("c***@example.com").count()) === 2);
  check("the staff list fits a phone", !(await wide(staff)));
  await staff.locator("section[aria-labelledby=staff-outbox-heading]").screenshot({ path: resolve(evidence, "outbox_phone.png") });
  check("no page errors", errors.length === 0);
} catch (error) {
  check("the run finished", false);
  console.error(error.stack);
} finally {
  await browser?.close();
  site?.httpServer.close();
  api.stdin.write("quit\n");
  await new Promise((done) => api.once("exit", done));
}
await writeFile(resolve(evidence, "messages_check.json"), JSON.stringify(results, null, 2) + "\n");
process.exit(results.every((item) => item.ok) ? 0 : 1);
