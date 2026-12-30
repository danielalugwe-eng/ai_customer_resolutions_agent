// The refund journey in a real browser (Edge), on the SQLite stand-in. No real money or data.
// Run from the repository root:  node qa/session_021/refund_check.mjs <evidence folder>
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
const origin = "http://127.0.0.1:15210";
const password = `Fictional-${randomBytes(9).toString("hex")}`;
const people = ["ana", "manager", "ben"];
const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  [
    "-B", "-m", "qa.session_005.serve_standin", "--port", "18121", "--origin", origin,
    "--staff-password-env", "REFUND_CHECK_PASSWORD",
    ...people.flatMap((name) => ["--staff", `juniper:${name}@example.com`]),
  ],
  { cwd: root, env: { ...process.env, REFUND_CHECK_PASSWORD: password } },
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
      host: "127.0.0.1", port: 15210, strictPort: true,
      proxy: { "/api": "http://127.0.0.1:18121" },
    },
  });
  browser = await chromium.launch({ channel: "msedge", headless: true });

  const shopper = await (await browser.newContext()).newPage();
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
      { "Idempotency-Key": "refund-check-" + crypto.randomUUID() });
    return (await (await fetch(`${base}/orders/${bought.order_id}`)).json()).reference;
  }, { password, email: `c-${randomUUID().slice(0, 8)}@example.com` });

  const errors = [];
  async function staff(name, viewport = { width: 1280, height: 900 }) {
    const page = await (await browser.newContext({ viewport })).newPage();
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(origin + "/juniper/staff/support", { waitUntil: "networkidle" });
    await page.getByLabel("Staff email").fill(`${name}@example.com`);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in to staff desk" }).click();
    await page.getByRole("button", { name: "Open refunds" }).click();
    return page;
  }
  async function ask(page, amount, cause, reason) {
    const form = page.getByRole("form", { name: "Ask for a refund" });
    await form.getByLabel("Order reference").fill(reference);
    await form.getByLabel("Amount in dollars").fill(amount);
    await form.getByLabel("Why the money goes back").selectOption(cause);
    await form.getByLabel(/What happened/).fill(reason);
    await form.getByRole("button", { name: "Ask for this refund" }).click();
  }
  const seen = (locator) => locator.waitFor({ timeout: 8000 }).then(() => true, () => false);

  const ana = await staff("ana");
  await ask(ana, "5", "change_of_mind", "Does not like the colour");
  check("a change of mind before delivery is refused", await seen(ana.getByText(/has not been delivered/)));
  const longAgo = new Date(Date.now() + 1000).toISOString();
  await command(`deliver ${reference} ${longAgo}`);
  await ask(ana, "5", "change_of_mind", "Does not like the colour");
  check("after delivery it is accepted", await seen(ana.getByText(/A Manager must check it next/)));
  check("the last day is shown", await seen(ana.getByText(/Last day to return/)));
  check("the person who asked gets no approve button", (await ana.getByRole("button", { name: "Approve" }).count()) === 0);
  await ask(ana, "9999", "shop_mistake", "More than the order cost");
  check("more than the order cost is refused", await seen(ana.getByText(/cannot be more than the order cost/)));

  const manager = await staff("manager", { width: 390, height: 844 });
  await manager.getByLabel(/Evidence you saw/).fill("The order record matches");
  const wide = await manager.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  check("on a phone nothing sticks out sideways", !wide);
  await manager.getByRole("region", { name: "Refunds" }).screenshot({ path: resolve(evidence, "manager_phone.png") });
  await manager.keyboard.press("Tab");
  await manager.keyboard.press("Enter");
  check("the Manager approves with the keyboard only", await seen(manager.getByText(/Another person must pay it/)));
  check("the Manager gets no pay button", (await manager.getByRole("button", { name: /^Pay/ }).count()) === 0);

  const ben = await staff("ben");
  await ben.getByRole("button", { name: /^Pay the refund/ }).dblclick();
  check("a third person pays", await seen(ben.getByText("The refund is paid.")));
  check("the card says paid", await seen(ben.getByText("Paid", { exact: true })));
  await ben.getByRole("region", { name: "Refunds" }).screenshot({ path: resolve(evidence, "paid_desktop.png") });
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
await writeFile(resolve(evidence, "refund_check.json"), JSON.stringify(results, null, 2) + "\n");
process.exit(results.every((item) => item.ok) ? 0 : 1);
