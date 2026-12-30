// The Session 024 screens in a real browser (Edge), on the SQLite stand-in. No real money or data.
// Build the website first. Run from the repository root:  node qa/session_024/desk_check.mjs <evidence folder>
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
const origin = "http://127.0.0.1:15240";
const password = `Fictional-${randomBytes(9).toString("hex")}`;
const people = ["ana", "manager", "boss"];
const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  [
    "-B", "-m", "qa.session_005.serve_standin", "--port", "18124", "--origin", origin,
    "--staff-password-env", "DESK_CHECK_PASSWORD",
    ...people.flatMap((name) => ["--staff", `juniper:${name}@example.com`]),
  ],
  { cwd: root, env: { ...process.env, DESK_CHECK_PASSWORD: password } },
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
let shown;
try {
  await command("manager juniper manager@example.com");
  await command("manager juniper boss@example.com");
  site = await preview({
    root: resolve(root, "frontend"),
    configFile: false,
    logLevel: "error",
    preview: {
      host: "127.0.0.1", port: 15240, strictPort: true,
      proxy: { "/api": "http://127.0.0.1:18124" },
    },
  });
  browser = await chromium.launch({ channel: "msedge", headless: true });

  const errors = [];
  const seen = (locator) => locator.first().waitFor({ timeout: 8000 }).then(() => true, () => false);
  const fits = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
  const button = (page, name) => page.getByRole("button", { name });
  async function open(path, viewport = { width: 1280, height: 900 }) {
    const page = await (await browser.newContext({ viewport })).newPage();
    page.setDefaultTimeout(10000);
    page.on("pageerror", (error) => errors.push(error.message));
    shown = page;
    await page.goto(origin + path, { waitUntil: "networkidle" });
    return page;
  }
  async function staff(name, viewport) {
    const page = await open("/juniper/staff/support", viewport);
    await page.getByLabel("Staff email").fill(`${name}@example.com`);
    await page.getByLabel("Password").fill(password);
    await button(page, "Sign in to staff desk").click();
    await button(page, "Open refunds").waitFor();
    return page;
  }

  // Shop rules: one Manager writes, the other approves.
  const manager = await staff("manager");
  await button(manager, "Open control room").click();
  for (const [title, text] of [
    ["Cancellations", "One item may be cancelled before the order is sent."],
    ["Returns", "One item may be returned within 30 days after delivery."],
  ]) {
    await manager.getByText(new RegExp(`^${title}:`)).click();
    await manager.getByLabel(`New text for ${title}`).fill(text);
    await button(manager, `Save draft for ${title}`).click();
    await manager.getByText(new RegExp(`^${title}:.*a draft is waiting`)).waitFor();
  }
  const row = manager.getByRole("row").filter({ has: manager.getByRole("textbox") }).first();
  await row.getByRole("textbox").fill("42.50");
  await row.getByRole("button").click();
  check("a Manager changes a price", (await seen(manager.getByText(/now costs 42\.50 dollars/))) && (await row.innerText()).includes("$42.50"));
  const names = manager.getByRole("listitem").filter({ has: manager.getByRole("textbox", { name: /new name/i }) }).last();
  await names.getByRole("textbox").fill("Practice Name");
  await names.getByRole("button").click();
  check("a Manager changes a product name", await seen(manager.getByText(/is now called Practice Name/)));
  check("the author gets no approve button", (await button(manager, /^Approve (Returns|Cancellations)/).count()) === 0);
  const boss = await staff("boss", { width: 390, height: 844 });
  await button(boss, "Open control room").click();
  for (const title of ["Cancellations", "Returns"]) {
    await boss.getByText(new RegExp(`^${title}:`)).click();
    await button(boss, new RegExp(`^Approve ${title}`)).click();
    check(`${title}: another Manager approves`, await seen(boss.getByText(new RegExp(`^${title}: desk-\\d+ in force`))));
  }
  check("the keyboard position moves to the result", await boss.evaluate(() => document.activeElement?.textContent.includes("are approved")));
  check("the rules screen fits a phone", await fits(boss));
  await boss.screenshot({ path: resolve(evidence, "rules_phone.png"), fullPage: true });

  // A customer buys two things and cancels one from the chat.
  const shopper = await open("/juniper");
  const order = await shopper.evaluate(async ({ password, email }) => {
    const base = "/api/v1/merchants/juniper";
    const read = async (path) => (await fetch(base + path)).json();
    let token = (await read("/auth/csrf")).csrf_token;
    const send = async (method, path, body, extra = {}) => {
      const reply = await fetch(base + path, {
        method, body: JSON.stringify(body),
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token, ...extra },
      });
      if (!reply.ok) throw new Error(path + (await reply.text()));
      return reply.json();
    };
    token = (await send("POST", "/auth/register", { email, password, display_name: "Invented" })).csrf_token;
    let bought = 0;
    for (const { id } of (await read("/products")).items) {
      const variant = (await read(`/products/${id}`)).variants.find((row) => row.available_quantity > 0 && row.price_minor <= 10000);
      if (!variant) continue;
      await send("PUT", `/cart/items/${variant.id}`, { quantity: 1 });
      if (++bought === 2) break;
    }
    const cart = await read("/cart");
    const { order_id } = await send("POST", "/checkouts",
      { cart_version: cart.version, simulation_outcome: "success" },
      { "Idempotency-Key": "desk-check-" + crypto.randomUUID() });
    return { id: order_id, reference: (await read(`/orders/${order_id}`)).reference };
  }, { password, email: `c-${randomUUID().slice(0, 8)}@example.com` });

  await shopper.goto(origin + "/juniper/support", { waitUntil: "networkidle" });
  await button(shopper, "Start a conversation").first().click();
  async function write(text) {
    await shopper.getByLabel("Your message").fill(text);
    await button(shopper, "Send message").click();
    await shopper.locator(".support-messages").getByText(text, { exact: true }).last().waitFor();
    await shopper.getByText("Sending…").waitFor({ state: "detached" });
  }
  await write("I want to cancel one item");
  await button(shopper, /^Cancel /).first().click();
  check("nothing is cancelled before the customer confirms", await button(shopper, "Confirm cancellation").isDisabled());
  await shopper.getByLabel(/I confirm I want to cancel/).check();
  await button(shopper, "Confirm cancellation").click();
  check("the chat cancels one item after the customer confirms", await seen(shopper.getByText(/was cancelled\. The shop team checks the refund of its price/)));

  // A person takes the chat over.
  await write("I want to speak to a human");
  check("the customer sees one review notice", await seen(shopper.getByText(/Saved for human review/)));
  const ana = await staff("ana");
  await button(ana, "Claim case").click();
  await ana.getByText(/You answer this chat/).waitFor();
  await write("Is anyone there?");
  check("the customer is told that a person answers", await seen(shopper.getByText(/A person from the shop team is handling this chat/)));
  check("the older notice is gone", (await shopper.getByText(/Saved for human review/).count()) === 0);
  await button(ana, "Hand back to the assistant").click();
  check("a chat with an unanswered message cannot be handed back", await seen(ana.getByText(/Reply first, then hand back/)));
  check("staff then see the customer's message", await seen(ana.getByText("Is anyone there?")));

  await manager.reload({ waitUntil: "networkidle" });
  check("a Manager sees the case of a colleague", await seen(manager.getByText("With a colleague", { exact: true })));
  check("and that the customer waits", await seen(manager.getByText("The customer is waiting for a person.")));

  await ana.getByLabel("Reply to customer").fill("Which colour did you order?");
  await button(ana, "Send and wait for an answer").click();
  check("the case waits for the customer", await seen(ana.getByText("Waiting for the customer", { exact: true })));
  await button(shopper, "Refresh conversation").click();
  check("the customer sees the question", await seen(shopper.getByText(/The shop team asked you a question/)));
  await shopper.setViewportSize({ width: 390, height: 844 });
  check("the chat fits a phone", await fits(shopper));
  await shopper.screenshot({ path: resolve(evidence, "question_phone.png"), fullPage: true });
  await ana.getByLabel("Reply to customer").fill("All is well with your order.");
  await button(ana, "Send verified staff reply").click();
  await ana.getByText(/You answer this chat/).waitFor();
  await button(ana, "Hand back to the assistant").focus();
  await ana.keyboard.press("Enter");
  check("the keyboard hands the chat back", await seen(ana.getByText(/The assistant answers new messages/)));
  check("the keyboard position moves to the case", await ana.waitForFunction(() => document.activeElement?.id === "staff-case-heading").then(() => true, () => false));
  await write("Where is my order?");
  check("the assistant answers again", (await shopper.locator(".support-messages > li").last().innerText()).includes(order.reference));

  await manager.reload({ waitUntil: "networkidle" });
  await button(manager, "Take over case").click();
  check("a Manager takes the case over", await seen(manager.getByText(/You answer this chat/)));
  await manager.screenshot({ path: resolve(evidence, "case_desktop.png"), fullPage: true });

  // The other item is returned, and its refund is refused and asked for again.
  await command(`deliver ${order.reference} ${new Date(Date.now() + 1000).toISOString()}`);
  await shopper.goto(`${origin}/juniper/orders/${order.id}`, { waitUntil: "networkidle" });
  await button(shopper, /^Return /).first().click();
  await shopper.getByLabel(/Why are you returning it/).fill("It does not fit on my desk.");
  await shopper.getByLabel(/I confirm I want to return/).check();
  await button(shopper, "Send return request").click();
  check("one item is returned from the order page", await seen(shopper.getByText(/Your return of .* was approved/)));
  check("the order page fits a phone", await fits(shopper));

  await button(ana, "Open refunds").click();
  const asks = button(ana, /^Ask for the refund of/);
  await asks.first().waitFor();
  check("both items wait for a refund", (await asks.count()) === 2);
  await asks.first().click();
  await ana.getByText(/A Manager must check it next/).waitFor();
  await button(boss, "Open refunds").click();
  await boss.getByLabel(/Evidence you saw/).fill("The item has not arrived yet.");
  await button(boss, "Refuse").click();
  await boss.getByText("You refused the refund.").waitFor();
  await ana.reload({ waitUntil: "networkidle" });
  await button(ana, "Open refunds").click();
  await asks.first().click();
  await ana.getByText(/A Manager must check it next/).waitFor();
  check("a refused refund can be asked for again", await seen(button(ana, /^Ask again for the refund of/)));
  check("staff see the other refund on the order", await seen(ana.getByText(/Other refunds on this order/)));
  await button(ana, /^Ask again for the refund of/).click();
  check("asking again is accepted", await button(ana, /^Ask again for the refund of/).waitFor({ state: "detached" }).then(() => true, () => false));
  await ana.locator("section[aria-labelledby=staff-refunds-heading]").screenshot({ path: resolve(evidence, "refunds_desktop.png") });
  await boss.reload({ waitUntil: "networkidle" });
  await button(boss, "Open refunds").click();
  await boss.getByLabel(/Evidence you saw/).first().fill("I have the item here.");
  await button(boss, "Approve").first().click();
  await boss.getByText(/Another person must pay it/).waitFor();
  await manager.reload({ waitUntil: "networkidle" });
  await button(manager, "Open refunds").click();
  await button(manager, /^Pay the refund/).click();
  check("a third person pays the refund", await seen(manager.getByText(/no real money moved/)));
  check("no page errors", errors.length === 0);
} catch (error) {
  check("the run finished", false);
  console.error(error.stack);
  await shown?.screenshot({ path: resolve(evidence, "stopped_here.png"), fullPage: true }).catch(() => {});
} finally {
  await browser?.close();
  site?.httpServer.close();
  api.stdin.write("quit\n");
  await new Promise((done) => api.once("exit", done));
}
await writeFile(resolve(evidence, "desk_check.json"), JSON.stringify(results, null, 2) + "\n");
process.exit(results.every((item) => item.ok) ? 0 : 1);
