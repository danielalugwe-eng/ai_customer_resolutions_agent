// What Session 008 did not cover, checked in a real browser (Edge) over the SQLite stand-in.
// Run from the repository root:  node qa/session_009/frontend_qa.mjs <evidence folder> [FE-01,FE-02]
// The optional list runs only those scenarios. It starts its own API (port 18110) and website
// (port 15190) and stops both at the end. Two-minute checks use real waiting time.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import {
  mkdir,
  mkdtemp,
  readFile,
  readdir,
  rm,
  writeFile,
} from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";
import {
  createServer,
  preview,
} from "../../frontend/node_modules/vite/dist/node/index.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
const only = process.argv[3]?.split(",");
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:15190";
const shopApi = (slug) => `${origin}/api/v1/merchants/${slug}`;
const SNEAKER = "71c0604e-96a4-552f-9b48-520e0cfa02d4";
const HTML = `<img src=x onerror="window.broken=1"><script>window.broken=1</script><b>Bold</b>`;
const password = `Fictional-${randomBytes(12).toString("hex")}`;
const desktop = { viewport: { width: 1440, height: 900 } };
const scenarios = [];
const consoleErrors = [];
let current = "SETUP";
let provoked = false;

function pause(ms) {
  return new Promise((done) => setTimeout(done, ms));
}

async function startApi() {
  const names = Array.from({ length: 9 }, (_, index) => `desk${index + 1}`);
  const api = spawn(
    resolve(root, "backend/.venv/Scripts/python.exe"),
    [
      "-B",
      "-m",
      "qa.session_009.serve_frontend_qa",
      "--port",
      "18110",
      "--origin",
      origin,
      ...names.flatMap((name) => ["--staff", `juniper:${name}@example.com`]),
      "--staff",
      "harbor:harbordesk@example.com",
      "--staff-password-env",
      "STANDIN_STAFF_PASSWORD",
    ],
    { cwd: root, env: { ...process.env, STANDIN_STAFF_PASSWORD: password } },
  );
  api.stderr.on("data", (chunk) => process.stderr.write(chunk));
  const exited = new Promise((done) => api.on("exit", done));
  const waiting = [];
  createInterface({ input: api.stdout }).on("line", (line) =>
    waiting.shift()?.(line),
  );
  const reply = () => new Promise((done) => waiting.push(done));
  await Promise.race([
    reply(),
    exited.then(() => Promise.reject(new Error("The stand-in stopped early"))),
  ]);
  // The stand-in says it is ready just before its port opens.
  while (
    !(await fetch("http://127.0.0.1:18110/api/v1/merchants").then(
      (answer) => answer.ok,
      () => false,
    ))
  )
    await pause(200);
  return {
    async command(text) {
      const answer = reply();
      api.stdin.write(text + "\n");
      const result = JSON.parse(await answer);
      if (result.error) throw new Error(`${text}: ${result.error}`);
      return result.ok;
    },
    async stop() {
      api.stdin.write("quit\n");
      await exited;
    },
  };
}

process.env.M1_API_PROXY_TARGET = "http://127.0.0.1:18110";
let vite = await createServer({
  root: resolve(root, "frontend"),
  configFile: resolve(root, "frontend/vite.config.ts"),
  logLevel: "silent",
  server: { host: "127.0.0.1", port: 15190, strictPort: true },
});
let server = await startApi();
let browser;

// One scenario: plain-English facts for the report, its checks and its pictures.
async function scenario(id, facts, run) {
  if (only && !only.includes(id)) return;
  current = id;
  provoked = Boolean(facts.provoked);
  const started = Date.now();
  const checks = [];
  const pictures = [];
  const tools = {
    check(what, passed, detail = "") {
      checks.push({ what, outcome: passed ? "PASS" : "FAIL", detail });
      console.log(`${passed ? "PASS" : "FAIL"} ${id} ${what} ${detail}`);
    },
    async shot(target, name) {
      const file = `${id}_${pictures.length + 1}_${name}.png`;
      await target.screenshot({ path: resolve(evidence, file) });
      pictures.push(file);
    },
  };
  try {
    await run(tools);
  } catch (error) {
    tools.check(
      "The scenario reached its end",
      false,
      String(error).slice(0, 500),
    );
    const pages = browser.contexts().flatMap((context) => context.pages());
    if (pages.length)
      await tools.shot(pages.at(-1), "stopped_here").catch(() => {});
  }
  const failed = checks.some((item) => item.outcome === "FAIL");
  const { provoked: _, ...meaning } = facts;
  scenarios.push({
    id,
    ...meaning,
    outcome: failed ? "FAIL" : "PASS",
    started_at: new Date(started).toISOString(),
    seconds: Math.round((Date.now() - started) / 1000),
    checks,
    pictures,
  });
}

const button = (page, name) => page.getByRole("button", { name, exact: true });
const field = (page, name) => page.getByLabel(name, { exact: true });
// True when a person can see the element without scrolling.
async function inView(page, target) {
  await page.waitForTimeout(600);
  return target.evaluate((element) => {
    const { top, bottom } = element.getBoundingClientRect();
    return top >= 0 && bottom <= window.innerHeight;
  });
}
const composer = (page) => page.getByRole("textbox", { name: "Your message" });

async function newPage(context) {
  const page = await context.newPage();
  const note = (text) => {
    if (!provoked)
      consoleErrors.push({ scenario: current, page: page.url(), text });
  };
  page.on("pageerror", (error) => note(`script error: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") note(message.text());
  });
  return page;
}

async function person(slug, name, options = desktop) {
  const page = await newPage(await browser.newContext(options));
  await server.command("clear-limits");
  await page.goto(`${origin}/${slug}/register`);
  await field(page, "Display name").fill(name);
  const email = `${name.toLowerCase().replace(/[^a-z0-9]/g, "")}@example.com`;
  await field(page, "Email").fill(email);
  await field(page, "Password").fill(password);
  await button(page, "Create account").click();
  await page.waitForURL(`**/${slug}/account`);
  return page;
}

async function addToCart(page, slug) {
  if (slug === "juniper")
    await page.goto(`${origin}/juniper/products/${SNEAKER}`);
  else {
    await page.goto(`${origin}/${slug}/catalogue`);
    await page.locator(".product-card-link").first().click();
  }
  await page.getByRole("button", { name: /^Add to cart/ }).click();
  await page.getByRole("link", { name: "View cart →" }).waitFor();
}

async function buy(page, slug = "juniper") {
  await addToCart(page, slug);
  await page.goto(`${origin}/${slug}/checkout`);
  await button(page, "Place order").click();
  return (await page.locator(".order-reference").innerText()).trim();
}

async function orders(page, slug = "juniper") {
  return (await (await page.request.get(`${shopApi(slug)}/orders`)).json())
    .items;
}

async function newConversation(page) {
  await page.goto(`${origin}/juniper/support`);
  await button(page, "Start a conversation").click();
  await page.getByRole("group", { name: "Example questions" }).waitFor();
  await page.getByText("Starting…").waitFor({ state: "detached" });
}

const replies = (page) =>
  page.locator(".support-message.assistant:not(.chat-typing)");

async function send(page, text) {
  const before = await replies(page).count();
  await composer(page).fill(text);
  await button(page, "Send message").click();
  await replies(page).nth(before).waitFor();
  await button(page, "Send message").waitFor();
  return replies(page)
    .nth(before)
    .locator(".support-message-content")
    .innerText();
}

const panel = (page) => page.locator(".support-panel");

async function inspectorShot(page, shot, name = "inspector") {
  const inspector = await newPage(page.context());
  await inspector.goto(`${origin}/juniper/support/inspector`);
  const timeline = inspector.locator("section", {
    has: inspector.getByRole("heading", { name: "Live timeline" }),
  });
  await timeline.last().locator(".inspector-run").first().waitFor();
  await inspector
    .getByRole("heading", { name: "Live timeline" })
    .evaluate((element) => element.scrollIntoView());
  await shot(inspector, name);
  await inspector.close();
}

async function staffSignIn(page, name, slug = "juniper") {
  await server.command("clear-limits");
  if (!page.url().endsWith(`${slug}/staff/support`))
    await page.goto(`${origin}/${slug}/staff/support`);
  await page.getByLabel("Staff email").fill(`${name}@example.com`);
  await page.getByLabel("Password").fill(password);
  await button(page, "Sign in to staff desk").click();
  await page.getByText(`Signed in as Store staff (${name})`).waitFor();
}

async function staffDesk(name, slug = "juniper") {
  const page = await newPage(await browser.newContext(desktop));
  await staffSignIn(page, name, slug);
  return page;
}

async function claim(desk, reference) {
  await field(desk, "Find a case").fill(reference);
  await button(desk, "Claim case").click();
  const heading = desk.locator("#staff-case-heading", { hasText: reference });
  await heading.waitFor();
  return heading;
}

const RAW = [
  [/[{}[\]]/, "brackets"],
  [/\d{4}-\d{2}-\d{2}T\d{2}/, "a computer date"],
  [/minor units/i, "minor units"],
  [/\b[a-z]+_[a-z_]+\b/, "an internal_name"],
  [/\b(None|null|undefined|True|False)\b/, "a program value"],
];
const rawIn = (text) =>
  RAW.filter(([pattern]) => pattern.test(text)).map(
    ([pattern, name]) => `${name}: ${text.match(pattern)[0]}`,
  );

async function chatScenarios() {
  const buyer = await person("juniper", "Buyer");
  const reference = await buy(buyer);
  const order = (await orders(buyer))[0];
  await server.command(`ship ${reference}`);

  await scenario(
    "FE-01",
    {
      objective: "A reply about an order uses plain words",
      preconditions: "A customer with one shipped order",
      action: 'Ask "Where is my order?" and open "Evidence for this reply"',
      expected:
        "Options, date and status in words. No brackets, computer dates or internal names",
      automated_test: "frontend_qa.mjs; qa/session_009/test_fixed_defects.py",
    },
    async ({ check, shot }) => {
      await newConversation(buyer);
      await shot(panel(buyer), "initial");
      await composer(buyer).fill("Where is my order?");
      await shot(panel(buyer), "input");
      const reply = await send(buyer, "Where is my order?");
      await buyer.getByText("Evidence for this reply").last().click();
      await shot(panel(buyer), "result");
      const item = order.items[0];
      const options = Object.entries(item.attributes).map(
        ([name, value]) => `${name.replaceAll("_", " ")}: ${value}`,
      );
      check(
        "The reply names the order, the product, its quantity and its options",
        [reference, item.product_name, "quantity 1", ...options].every((text) =>
          reply.includes(text),
        ),
        reply.split("\n")[0],
      );
      check(
        "The latest event has a date a person can read",
        /shipped on \d{1,2} [A-Z][a-z]+ \d{4} at \d{2}:\d{2} UTC/.test(reply),
        reply.match(/Latest[^\n]*/)?.[0],
      );
      check(
        "The reply holds no raw data",
        !rawIn(reply).length,
        rawIn(reply).join("; "),
      );
      const proof = await buyer
        .locator(".support-evidence ul")
        .last()
        .innerText();
      check(
        "The evidence list under the reply holds no raw data",
        !rawIn(proof).length,
        rawIn(proof).join("; ") || proof.replace(/\s+/g, " "),
      );
      await inspectorShot(buyer, shot);
    },
  );

  await scenario(
    "FE-02",
    {
      objective: "A reply about a payment shows a normal amount",
      preconditions: "The same customer and order",
      action: "Ask whether the payment for the order was charged",
      expected: "The same amount as the receipt, for example 79.00 USD",
      automated_test: "frontend_qa.mjs; qa/session_009/test_fixed_defects.py",
    },
    async ({ check, shot }) => {
      await newConversation(buyer);
      await shot(panel(buyer), "initial");
      const question = `Was my payment for order ${reference} charged?`;
      await composer(buyer).fill(question);
      await shot(panel(buyer), "input");
      const reply = await send(buyer, question);
      await shot(panel(buyer), "result");
      const amount = `amount ${(order.total_minor / 100).toFixed(2)} ${order.currency}`;
      check("The amount matches the order", reply.includes(amount), amount);
      check(
        "The reply holds no raw data",
        !rawIn(reply).length,
        rawIn(reply).join("; "),
      );
      await inspectorShot(buyer, shot);
    },
  );

  await scenario(
    "FE-03",
    {
      objective: "The review line appears only when a review is requested",
      preconditions: "A new conversation",
      action:
        "Ask about the order, ask for a human, then ask about the order again",
      expected:
        "Only the answer to the request for a human has the review line",
      automated_test: "frontend_qa.mjs; qa/session_009/test_fixed_defects.py",
    },
    async ({ check, shot }) => {
      await newConversation(buyer);
      await shot(panel(buyer), "initial");
      const before = await send(buyer, "Where is my order?");
      const asked = await send(buyer, "I want to speak to a human");
      await shot(panel(buyer), "review_requested");
      const after = await send(buyer, "Where is my order?");
      await shot(panel(buyer), "next_answer");
      const lines = (text) => text.split("Your reference is ESC-").length - 1;
      check(
        "Review lines: none, one, none",
        lines(before) === 0 && lines(asked) === 1 && lines(after) === 0,
        `${lines(before)}, ${lines(asked)}, ${lines(after)}`,
      );
      await inspectorShot(buyer, shot);
    },
  );

  await scenario(
    "FE-04",
    {
      objective: "HTML and script from a person are shown as plain text",
      preconditions:
        "A customer whose display name is also HTML; a staff member",
      action:
        "The customer asks for a human and sends HTML; staff open the case and reply with HTML",
      expected:
        "Both sides see the characters. No picture, bold text or script runs",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const author = await person("juniper", "<b>Mallory</b>");
      const greeting = author.getByRole("heading", { level: 1 });
      await greeting.filter({ hasText: "Hello" }).waitFor();
      check(
        "The display name is plain text on the account page",
        (await greeting.innerText()) === "Hello, <b>Mallory</b>.",
        await greeting.innerText(),
      );
      await newConversation(author);
      await shot(panel(author), "initial");
      const asked = await send(author, "I want to speak to a human");
      await composer(author).fill(HTML);
      await shot(panel(author), "input");
      await send(author, HTML);
      await shot(panel(author), "customer_side");
      const inert = async (page) =>
        (await page.evaluate(() => window.broken === undefined)) &&
        (await page.locator(".chat-log :is(img, script, b)").count()) === 0 &&
        (await page.locator(".chat-log").innerText()).includes(HTML);
      check("Customer side: plain text, nothing ran", await inert(author));
      const desk = await staffDesk("desk1");
      await claim(desk, asked.match(/ESC-[0-9A-F]+/)[0]);
      await shot(desk, "staff_side");
      check("Staff side: plain text, nothing ran", await inert(desk));
      await desk.getByLabel("Reply to customer").fill(`Staff ${HTML}`);
      await button(desk, "Send verified staff reply").click();
      await desk.locator(".support-message.staff").waitFor();
      await button(author, "Refresh conversation").click();
      const reply = author.locator(".support-message.staff");
      await reply.waitFor();
      check(
        "A staff reply with HTML is plain text for the customer",
        (await reply.innerText()).includes(`Staff ${HTML}`) &&
          (await inert(author)),
      );
      await shot(panel(author), "customer_sees_staff_reply");
      await inspectorShot(author, shot);
      await author.context().close();
      await desk.context().close();
    },
  );
  return buyer;
}

async function deskScenarios() {
  const filler = await person("juniper", "Filler");
  const { added, newest } = await server.command(
    "cases filler@example.com 130",
  );
  const desk = await staffDesk("desk2");

  await scenario(
    "FE-05",
    {
      objective: "Staff can find every open case when there are more than 100",
      preconditions: `${added} extra cases written to the temporary database`,
      action: "Open the desk, then search by subject and by reference",
      expected: "Every case is listed; the newest is found both ways and opens",
      automated_test:
        "frontend_qa.mjs; frontend/src/test/staff_case_drafts.test.tsx",
    },
    async ({ check, shot }) => {
      await desk.locator(".count-badge").waitFor();
      await shot(desk, "initial");
      const listed = desk.locator(".staff-case-card");
      const texts = await listed.allInnerTexts();
      const missing = Array.from(
        { length: added },
        (_, index) => `ESC-QA-${String(index + 1).padStart(4, "0")}`,
      ).filter((ref) => !texts.some((text) => text.includes(ref)));
      check(
        "All inserted cases are on screen and the counter agrees",
        !missing.length &&
          texts.length > 100 &&
          (await desk.locator(".count-badge").innerText()) ===
            String(texts.length),
        `${texts.length} listed, ${missing.length} missing`,
      );
      await field(desk, "Find a case").fill("Queue case 130");
      await shot(desk, "search");
      check(
        "The newest case is found by subject",
        (await listed.count()) === 1,
      );
      await field(desk, "Find a case").fill("zzzz");
      check(
        "A search without a match says so",
        await desk.getByText("No cases match “zzzz”.").isVisible(),
      );
      await claim(desk, newest);
      check("The newest case is found by reference and opens", true, newest);
      await shot(desk, "result");
    },
  );

  await scenario(
    "FE-06",
    {
      objective: "Staff are told when a long conversation is not complete",
      preconditions:
        "One case with 130 messages, one with 3 (temporary database)",
      action: "Staff open both; the customer opens the long one",
      expected:
        "A notice on the long case only. The customer can load all 130 messages",
      automated_test:
        "frontend_qa.mjs; frontend/src/test/staff_case_drafts.test.tsx",
    },
    async ({ check, shot }) => {
      await server.command(`messages ${newest} 130`);
      await server.command("messages ESC-QA-0001 3");
      await claim(desk, "ESC-QA-0001");
      const notice = desk.getByText(/Only the latest 100 messages are here/);
      check("No notice on the short case", (await notice.count()) === 0);
      await shot(desk, "short_case");
      await field(desk, "Find a case").fill(newest);
      await button(desk, "Open case").click();
      await desk.locator("#staff-case-heading", { hasText: newest }).waitFor();
      check(
        "The long case says that older messages are not shown",
        (await notice.isVisible()) &&
          (await desk.locator(".support-message").count()) === 100 &&
          (await desk
            .getByText("Message number 130", { exact: true })
            .count()) === 1,
      );
      await shot(desk, "long_case");
      await filler.goto(`${origin}/juniper/support`);
      await filler.getByText("SUP-QA-0130").first().click();
      await button(filler, "Load earlier messages").click();
      await filler.getByText("Message number 1", { exact: true }).waitFor();
      const seen = await filler.locator(".support-message").count();
      check("The customer can load all messages", seen === 130, `${seen}`);
      await shot(panel(filler), "customer_side");
    },
  );
  await desk.context().close();

  await scenario(
    "FE-07",
    {
      objective: "A switched-off staff account does not block a colleague",
      preconditions: "desk3 is signed in with a case open and unsent text",
      action:
        "Switch desk3 off; return to the page; a colleague signs in there",
      expected:
        "The case goes, the sign-in form works, desk3 is refused and the colleague gets in",
      provoked: true,
      automated_test: "frontend_qa.mjs; qa/session_009/test_fixed_defects.py",
    },
    async ({ check, shot }) => {
      const shared = await staffDesk("desk3");
      await claim(shared, "ESC-QA-0002");
      await shared.getByLabel("Reply to customer").fill("Private unsent words");
      await shot(shared, "initial");
      await server.command("deactivate desk3@example.com");
      await shared.evaluate(() => window.dispatchEvent(new Event("focus")));
      await shared.getByText("Your staff session has ended").waitFor();
      check(
        "The case and the unsent words leave the screen",
        !(await shared.content()).match(/ESC-QA-0002|Private unsent words/),
      );
      await shot(shared, "switched_off");
      await shared.reload();
      await shared.getByLabel("Staff email").waitFor();
      await shared.getByLabel("Staff email").fill("desk3@example.com");
      await shared.getByLabel("Password").fill(password);
      await button(shared, "Sign in to staff desk").click();
      const refused = await shared.getByRole("alert").innerText();
      check(
        "The switched-off account cannot sign in",
        refused.includes("incorrect"),
        refused,
      );
      await shot(shared, "old_account_refused");
      await staffSignIn(shared, "desk4");
      await shared.locator(".count-badge").waitFor();
      check("A colleague signs in on the same browser", true);
      await shot(shared, "colleague_signed_in");
      await shared.context().close();
    },
  );
  return filler;
}

async function clockScenario(
  id,
  name,
  facts,
  change,
  { outage, returnsAs, covered },
) {
  await scenario(
    id,
    {
      preconditions: `${name} has a case open with unsent text`,
      provoked: true,
      automated_test:
        "frontend_qa.mjs; frontend/src/test/staff_case_drafts.test.tsx",
      ...facts,
    },
    async ({ check, shot }) => {
      const context = await browser.newContext(desktop);
      await context.addInitScript(() => {
        const real = Date.now.bind(Date);
        window.clockShift = 0;
        Date.now = () => real() + window.clockShift;
      });
      const page = await newPage(context);
      await staffSignIn(page, name);
      let confirmed = Date.now();
      page.on("response", (response) => {
        if (response.url().endsWith("/staff/session") && response.ok())
          confirmed = Date.now();
      });
      const heading = await claim(page, `ESC-QA-00${10 + Number(name.at(-1))}`);
      const box = page.getByLabel("Reply to customer");
      await box.fill("Unsent text");
      await shot(page, "initial");
      const block = (route) => route.abort();
      if (outage) await page.route("**/staff/**", block);
      await page.evaluate((shift) => {
        window.clockShift = shift;
      }, change);
      const changed = Date.now();
      const hidden = page.getByText(/Cases are hidden until we can confirm/);

      if (!covered) {
        let wrong = false;
        while (Date.now() - changed < 130_000) {
          if ((await hidden.isVisible()) || !(await heading.isVisible()))
            wrong = true;
          await pause(1000);
        }
        check("The case stays open for 130 seconds", !wrong);
        check(
          "The unsent text is still there",
          (await box.inputValue()) === "Unsent text",
        );
        await shot(page, "result");
        await context.close();
        return;
      }

      await hidden.waitFor({ timeout: 135_000 });
      const seconds = (Date.now() - confirmed) / 1000;
      const limit = outage ? 120.5 : 3;
      const waited = outage ? seconds : (Date.now() - changed) / 1000;
      check(
        outage
          ? "Hidden within two minutes of the last successful check"
          : "Hidden within three seconds of the jump",
        waited <= limit &&
          !(await heading.isVisible()) &&
          !(await box.isVisible()),
        `${waited.toFixed(1)} s`,
      );
      await shot(page, "hidden");

      if (returnsAs) {
        const other = await newPage(context);
        await other.goto(`${origin}/juniper/staff/support`);
        await button(other, "Sign out of staff desk").click();
        await other.getByLabel("Staff email").waitFor();
        await staffSignIn(other, returnsAs);
        await page.evaluate(() => {
          window.reappeared = false;
          const watch = () => {
            const shown = document.querySelector("#staff-case-heading");
            if (shown?.checkVisibility() && shown.textContent.includes("ESC-"))
              window.reappeared = true;
            requestAnimationFrame(watch);
          };
          watch();
        });
        await page.unroute("**/staff/**", block);
        await page
          .getByText(`Signed in as Store staff (${returnsAs})`)
          .waitFor({ timeout: 75_000 });
        check(
          `${returnsAs} never sees the hidden case or the text`,
          !(await page.evaluate(() => window.reappeared)) &&
            (await box.count()) === 0,
        );
        await shot(page, "other_person");
      } else {
        const asked = Date.now();
        if (outage) await page.unroute("**/staff/**", block);
        await heading.waitFor({ timeout: 75_000 });
        check(
          "The same person gets the case and the unsent text back",
          (await box.inputValue()) === "Unsent text",
          `${((Date.now() - asked) / 1000).toFixed(1)} s later`,
        );
        await shot(page, "same_person_again");
      }
      await context.close();
    },
  );
}

async function clockScenarios() {
  const hour = 3_600_000;
  await Promise.all([
    clockScenario(
      "FE-08",
      "desk5",
      {
        objective: "Two-minute limit when the clock is set back one hour",
        action:
          "Stop the account checks, set the clock back, wait, let checks through",
        expected:
          "Hidden within two real minutes; the same person gets the text back",
      },
      -hour,
      { outage: true, covered: true },
    ),
    clockScenario(
      "FE-09",
      "desk6",
      {
        objective: "Clock set back, and another person signs in",
        action:
          "As FE-08, but desk1 signs in from another tab before checks return",
        expected:
          "Hidden within two real minutes; desk1 never sees the case or the text",
      },
      -hour,
      { outage: true, covered: true, returnsAs: "desk1" },
    ),
    clockScenario(
      "FE-10",
      "desk7",
      {
        objective: "The clock jumps forward ten minutes, as after a sleep",
        action: "Move the clock forward while the server works",
        expected:
          "Hidden at once; the case and text return after the next check",
      },
      hour / 6,
      { outage: false, covered: true },
    ),
    clockScenario(
      "FE-11",
      "desk8",
      {
        objective: "A clock set back does not hide a case without reason",
        action:
          "Set the clock back one hour while the server works; wait 130 s",
        expected: "The case and the unsent text stay",
      },
      -hour,
      { outage: false, covered: false },
    ),
  ]);
}

async function inspectorScenario() {
  await scenario(
    "FE-12",
    {
      objective: "A PASS whose events were erased is marked",
      preconditions: "The inspector holds one run of OA-14",
      action:
        "Choose PASS, then make the record look two hours old so the server erases it",
      expected: "Marked as erased on the page, in the list and in the export",
      automated_test: "frontend/src/test/session_005_inspector.test.tsx",
    },
    async ({ check, shot }) => {
      const chat = await person("juniper", "Tagger");
      const inspector = await newPage(chat.context());
      await inspector.goto(`${origin}/juniper/support/inspector`);
      const entry = inspector
        .getByRole("navigation", { name: "Scenarios" })
        .getByRole("button", { name: /^OA-14/ });
      await entry.click();
      await button(inspector, "Tag new messages as OA-14").click();
      await inspector
        .getByText("New messages are being tagged OA-14.")
        .waitFor();
      await shot(inspector, "initial");
      await newConversation(chat);
      await send(chat, "I want to speak to a human");
      await inspector.getByText("MATCHES EXPECTED", { exact: true }).waitFor();
      await inspector.getByRole("radio", { name: "PASS" }).check();
      await shot(inspector, "pass_recorded");
      const save = async (name) => {
        const download = inspector.waitForEvent("download");
        await button(inspector, "Export evidence").click();
        const file = resolve(evidence, name);
        await (await download).saveAs(file);
        const data = JSON.parse(await readFile(file, "utf8"));
        return data.scenarios.find((item) => item.id === "OA-14");
      };
      const before = await save("FE-12_export_before.json");
      check(
        "Before: the export has the events and no erased mark",
        before.owner_verdict_events_erased === false &&
          before.events.length > 0,
        `${before.events.length} events`,
      );
      await server.command("expire-inspector");
      const warning = inspector.getByText(
        "The events behind your PASS were erased",
      );
      await warning.waitFor({ timeout: 10_000 });
      await button(inspector, "I understand").click();
      check(
        "The page and the scenario list mark the PASS, also after the notice is closed",
        (await warning.isVisible()) &&
          (await entry.innerText()).includes("PASS (events erased)"),
        (await entry.innerText()).replace(/\s+/g, " "),
      );
      await inspector.evaluate(() => window.scrollTo(0, 0));
      await shot(inspector, "marked_as_erased");
      const after = await save("FE-12_export_after.json");
      check(
        "After: the export keeps the PASS, marks it, and has no events",
        after.owner_verdict === "PASS" &&
          after.owner_verdict_events_erased === true &&
          after.events.length === 0,
        `erased: ${after.owner_verdict_events_erased}`,
      );
      await chat.context().close();
    },
  );
}

const problem = (status) => ({
  status,
  json: {
    error: { code: "TEST", message: "Something went wrong. Please try again." },
  },
});

async function stateScenarios(buyer) {
  const order = (await orders(buyer))[0];
  const pages = [
    ["home", "", "**/products?*", ".product-card"],
    ["catalogue", "catalogue", "**/products?*", ".product-card"],
    [
      "product",
      `products/${SNEAKER}`,
      `**/products/${SNEAKER}`,
      ".add-to-cart",
    ],
    ["cart", "cart", "**/cart", ".cart-item, .empty-panel"],
    ["checkout", "checkout", "**/cart", ".checkout-panel, .empty-panel"],
    ["orders", "orders", "**/orders", ".order-card"],
    ["order", `orders/${order.id}`, "**/orders/*", ".tracking-panel"],
    ["support", "support", "**/support/conversations", ".support-history"],
  ];
  const only4api = (url) => url.includes("/api/");

  for (const [id, status, body, title] of [
    ["FE-13", 500, problem(500), "server error 500"],
    [
      "FE-14",
      503,
      { status: 503, contentType: "text/html", body: "<h1>Unavailable</h1>" },
      "503 with a web page instead of data",
    ],
  ])
    await scenario(
      id,
      {
        objective: `Every customer page is honest after a ${title}`,
        preconditions: "A signed-in customer",
        action: `Open eight pages while their data request answers ${status}; then let it work`,
        expected:
          "A clear message, no endless loading sign, no technical text, and a way to try again",
        provoked: true,
        automated_test: "frontend_qa.mjs",
      },
      async ({ check, shot }) => {
        const silent = [];
        const stuck = [];
        for (const [name, path, pattern, content] of pages) {
          const answer = (route) =>
            only4api(route.request().url())
              ? route.fulfill(body)
              : route.continue();
          await buyer.route(pattern, answer);
          await buyer.goto(`${origin}/juniper/${path}`);
          const alert = buyer.getByRole("alert").first();
          const shown = await alert.waitFor({ timeout: 8000 }).then(
            () => true,
            () => false,
          );
          const text = shown ? await alert.innerText() : "";
          const busy = await buyer.locator(".spinner").count();
          check(
            `${name}: message shown, no loading sign left, no technical text`,
            shown &&
              busy === 0 &&
              !/<|json|syntax|500|503|undefined/i.test(text),
            text.replace(/\s+/g, " "),
          );
          if (["catalogue", "product", "support"].includes(name))
            await shot(buyer, name);
          await buyer.unroute(pattern, answer);
          const again = button(buyer, "Try again");
          if (!(await again.count())) {
            silent.push(name);
            continue;
          }
          await again.first().click();
          await buyer
            .locator(content)
            .first()
            .waitFor({ timeout: 8000 })
            .catch(() => stuck.push(name));
        }
        check(
          "Every failed page offers a Try again button",
          !silent.length,
          silent.length ? `missing on: ${silent.join(", ")}` : "",
        );
        check(
          "Try again brings the content back",
          !stuck.length,
          stuck.join(", "),
        );
        await shot(buyer, "after_try_again");
      },
    );

  await scenario(
    "FE-15",
    {
      objective: "The staff desk is honest when its case list fails",
      preconditions: "The case list request answers 500",
      action: "Sign in as staff",
      expected:
        "A clear message, no endless 'Finding cases…', and a way to try again",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const desk = await newPage(await browser.newContext(desktop));
      await desk.goto(`${origin}/juniper/staff/support`);
      await shot(desk, "initial");
      await desk.route("**/staff/cases?*", (route) =>
        route.fulfill(problem(500)),
      );
      await staffSignIn(desk, "desk9");
      const alert = desk.getByRole("alert");
      await alert.waitFor();
      check("A message is shown", true, await alert.innerText());
      await pause(5000);
      await shot(desk, "list_failed");
      check(
        "'Finding cases…' is gone once the request has failed",
        (await desk.getByText("Finding cases…").count()) === 0,
        "looked five seconds after the failure",
      );
      check(
        "The desk offers a way to try again",
        (await desk
          .getByRole("button", { name: /again|refresh|retry/i })
          .count()) > 0,
      );
      await desk.context().close();
    },
  );

  await scenario(
    "FE-16",
    {
      objective:
        "Slow answers show a loading sign and never overwrite a newer search",
      preconditions: "The catalogue answer is held back for four seconds",
      action:
        "Open the catalogue; then start a slow search and a fast one after it",
      expected: "A loading sign first; the last search wins",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const guest = await newPage(await browser.newContext(desktop));
      await guest.route("**/products?*", async (route) => {
        if (!route.request().url().includes("search=sneaker"))
          await pause(4000);
        await route.continue().catch(() => {});
      });
      await guest.goto(`${origin}/juniper/catalogue`);
      const loading = guest.getByText("Loading the shop…");
      await loading.waitFor();
      check("A loading sign is shown while waiting", true);
      await shot(guest, "loading");
      await guest.locator(".product-card").first().waitFor();
      check("It goes when the answer arrives", (await loading.count()) === 0);
      const search = guest.getByRole("searchbox");
      await search.fill("shirt");
      await button(guest, "Search").click();
      // The page copies the address into the box just after a search, so a robot that
      // types within the same instant loses its text. A person needs longer than this.
      await guest.waitForURL("**/catalogue?search=shirt");
      await pause(300);
      await search.fill("sneaker");
      await button(guest, "Search").click();
      await guest.getByText(/matching “sneaker”/).waitFor();
      await pause(5000);
      const names = await guest.locator(".product-card h3").allInnerTexts();
      check(
        "The late answer of the first search is ignored",
        names.length > 0 && names.every((name) => /sneaker/i.test(name)),
        names.join(", "),
      );
      await shot(guest, "last_search_wins");
      await guest.context().close();
    },
  );

  await scenario(
    "FE-17",
    {
      objective: "A lost chat answer never creates a second message",
      preconditions:
        "The server saves the message but the answer is lost on the way",
      action: "Send a message, then press Retry same message",
      expected:
        "The text is kept, Retry is offered, and one question with one answer is saved",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      await newConversation(buyer);
      await composer(buyer).fill("Where is my order?");
      await shot(panel(buyer), "input");
      const keys = [];
      await buyer.route("**/messages", async (route) => {
        keys.push(route.request().postDataJSON().request_id);
        if (keys.length > 1) return route.continue();
        await route.fetch();
        await route.fulfill({ status: 503, body: "gone" });
      });
      await button(buyer, "Send message").click();
      await button(buyer, "Retry same message").waitFor();
      check(
        "The message is kept and the page says it may already be saved",
        (await composer(buyer).inputValue()) === "Where is my order?" &&
          (await buyer
            .getByText("The reply may already be saved.")
            .isVisible()),
      );
      await shot(panel(buyer), "answer_lost");
      await button(buyer, "Retry same message").click();
      await button(buyer, "Send message").waitFor();
      await buyer.unroute("**/messages");
      await buyer.reload();
      await replies(buyer).first().waitFor();
      const asked = await buyer.locator(".support-message.customer").count();
      const answered = await replies(buyer).count();
      check(
        "After Retry and a refresh there is one question and one answer",
        asked === 1 && answered === 1 && keys[0] === keys[1],
        `${asked} and ${answered}; the same request key was used: ${keys[0] === keys[1]}`,
      );
      await shot(panel(buyer), "after_retry");
      await inspectorShot(buyer, shot);
    },
  );

  await scenario(
    "FE-18",
    {
      objective:
        "Refresh and Back while the chat is waiting lose and double nothing",
      preconditions: "The chat answer takes three seconds",
      action: "Send, refresh at once; send again, press Back and then Forward",
      expected: "Each question is saved once and has one answer",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      await buyer.goto(`${origin}/juniper/orders`);
      await newConversation(buyer);
      await buyer.route("**/messages", async (route) => {
        const answer = await route.fetch();
        await pause(3000);
        await route.fulfill({ response: answer }).catch(() => {});
      });
      await composer(buyer).fill("Hello");
      await button(buyer, "Send message").click();
      await pause(1000);
      await shot(panel(buyer), "waiting");
      await buyer.reload();
      await replies(buyer).first().waitFor();
      const first = await buyer.locator(".support-message.customer").count();
      check(
        "After the refresh the question is there once",
        first === 1,
        `${first}`,
      );
      await shot(panel(buyer), "after_refresh");
      await composer(buyer).fill("Where is my order?");
      await button(buyer, "Send message").click();
      await pause(1000);
      await buyer.goBack();
      await pause(500);
      await buyer.goForward();
      await replies(buyer).nth(1).waitFor();
      await pause(3500);
      const asked = await buyer.locator(".support-message.customer").count();
      const answered = await replies(buyer).count();
      check(
        "After Back and Forward: two questions, two answers",
        asked === 2 && answered === 2,
        `${asked} and ${answered}`,
      );
      await shot(panel(buyer), "after_back_and_forward");
      await buyer.unroute("**/messages");
      await inspectorShot(buyer, shot);
    },
  );

  await scenario(
    "FE-19",
    {
      objective: "A slow or interrupted checkout creates one order",
      preconditions:
        "One item in the cart; the checkout answer takes three seconds",
      action:
        "Double-click the order button, refresh while waiting, retry, then press Back",
      expected: "Exactly one new order, and an empty cart",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const before = (await orders(buyer)).length;
      await addToCart(buyer, "juniper");
      await buyer.goto(`${origin}/juniper/checkout`);
      await button(buyer, "Place order").waitFor();
      await shot(buyer, "initial");
      let posts = 0;
      await buyer.route("**/checkouts", async (route) => {
        posts += 1;
        const answer = await route.fetch();
        await pause(3000);
        await route.fulfill({ response: answer }).catch(() => {});
      });
      await button(buyer, "Place order").dblclick();
      await button(buyer, "Placing your order…").waitFor();
      await pause(1000);
      check("The double click sends one request", posts === 1, `${posts}`);
      await shot(buyer, "waiting");
      await buyer.reload();
      await button(buyer, "Retry the same checkout").waitFor();
      await shot(buyer, "after_refresh");
      await button(buyer, "Retry the same checkout").click();
      const reference = (
        await buyer.locator(".order-reference").innerText()
      ).trim();
      await buyer.unroute("**/checkouts");
      await shot(buyer, "order_placed");
      await buyer.getByRole("link", { name: "View your order" }).click();
      await buyer.getByRole("heading", { name: reference }).waitFor();
      await buyer.goBack();
      await buyer.getByText("Your cart is waiting for an idea.").waitFor();
      check("Back shows an empty checkout, not a second purchase", true);
      const made = (await orders(buyer)).length - before;
      check("One new order is saved", made === 1, `${made}`);
      await shot(buyer, "after_back");
    },
  );

  await scenario(
    "FE-20",
    {
      objective:
        "Two tabs: a cart changed in one tab cannot surprise the other",
      preconditions: "Checkout is open in tab 1 with one item",
      action: "Change the quantity to 3 in tab 2, then order in tab 1",
      expected: "No order; tab 1 explains and shows the new cart",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const before = (await orders(buyer)).length;
      await addToCart(buyer, "juniper");
      await buyer.goto(`${origin}/juniper/checkout`);
      await buyer.getByText("Items (1)").waitFor();
      await shot(buyer, "tab1_initial");
      const tab = await newPage(buyer.context());
      await tab.goto(`${origin}/juniper/cart`);
      await tab.getByLabel(/^Quantity for/).fill("3");
      await tab.getByText("Items (3)").waitFor();
      await shot(tab, "tab2_changes_cart");
      await button(buyer, "Place order").click();
      const alert = buyer.getByRole("alert");
      await alert.waitFor();
      await buyer.getByText("Items (3)").waitFor();
      check(
        "Tab 1 explains why and shows three items",
        true,
        await alert.innerText(),
      );
      check(
        "The explanation is in view, without scrolling",
        await inView(buyer, alert),
        `the order button is in view, the message ${(await inView(buyer, alert)) ? "also" : "is above the window"}`,
      );
      check("No order was made", (await orders(buyer)).length === before);
      await shot(buyer, "tab1_result");
      await tab.getByRole("button", { name: /^Remove/ }).click();
      await tab.getByText("Your cart is empty.").waitFor();
      await tab.close();
    },
  );

  await scenario(
    "FE-37",
    {
      objective: "A customer sees the result of a failed payment",
      preconditions: "Checkout open with one item, 1440 by 900 window",
      action: "Place the order while the payment is declined",
      expected: "A message in view without scrolling; no successful order",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const before = (await orders(buyer)).length;
      await addToCart(buyer, "juniper");
      await buyer.goto(`${origin}/juniper/checkout`);
      // The shop has no payment choice, so the request itself asks for a declined payment.
      await buyer.route("**/checkouts", (route) =>
        route.continue({
          postData: { ...route.request().postDataJSON(), simulation_outcome: "failure" },
        }),
      );
      await shot(buyer, "input");
      await button(buyer, "Place order").click();
      const message = buyer.getByText(/Your payment did not go through/);
      await message.waitFor();
      await buyer.unroute("**/checkouts");
      check(
        "The message is in view, without scrolling",
        await inView(buyer, message),
      );
      await shot(buyer, "result");
      const made = (await orders(buyer)).filter(
        (item) => item.payment_status === "succeeded",
      ).length;
      check(
        "No successful order was added",
        made <= before,
        `${made} of ${before}`,
      );
      await buyer.goto(`${origin}/juniper/cart`);
      await buyer.getByRole("button", { name: /^Remove/ }).click();
      await buyer.getByText("Your cart is empty.").waitFor();
    },
  );

  await scenario(
    "FE-38",
    {
      objective: "Staff see that a reply was not sent",
      preconditions:
        "A case with a conversation open; the reply request answers 500",
      action:
        "Write a reply and send it; then let the request work and send again",
      expected:
        "A message in view, the text kept, and one reply after the second try",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const desk = await staffDesk("desk9");
      await server.command("messages ESC-QA-0004 12");
      await claim(desk, "ESC-QA-0004");
      const box = desk.getByLabel("Reply to customer");
      await box.fill("We are looking into this.");
      await shot(desk, "input");
      await desk.route("**/replies", (route) => route.fulfill(problem(500)));
      await button(desk, "Send verified staff reply").click();
      const alert = desk.getByRole("alert");
      await alert.waitFor();
      check(
        "The text is kept",
        (await box.inputValue()) === "We are looking into this.",
      );
      check(
        "The message is in view, without scrolling",
        await inView(desk, alert),
      );
      await shot(desk, "result");
      await desk.unroute("**/replies");
      await button(desk, "Send verified staff reply").click();
      await desk.locator(".support-message.staff").waitFor();
      check(
        "The second try sends one reply",
        (await desk.locator(".support-message.staff").count()) === 1,
      );
      await shot(desk, "after_second_try");
      await desk.context().close();
    },
  );

  await scenario(
    "FE-21",
    {
      objective: "Two tabs: another customer signs in on the same computer",
      preconditions:
        "Tab 1 shows customer A's account and an open chat with a draft",
      action:
        "Sign out and in as customer B in tab 2; use tab 1 without refreshing",
      expected:
        "Tab 1 never shows B's orders as if they were A's, and cannot send A's draft as B",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const second = await person("juniper", "SecondPerson");
      const otherOrder = await buy(second);
      await second.context().close();
      const tab1 = await person("juniper", "FirstPerson");
      await newConversation(tab1);
      await composer(tab1).fill("A private draft of the first person");
      const chat = tab1;
      const account = await newPage(tab1.context());
      await account.goto(`${origin}/juniper/account`);
      await account.getByText("Hello, FirstPerson.").waitFor();
      await shot(account, "tab1_first_person");
      const tab2 = await newPage(tab1.context());
      await tab2.goto(`${origin}/juniper/account`);
      await button(tab2, "Sign out").click();
      await tab2.getByText("Sign in to keep a cart").waitFor();
      await tab2.goto(`${origin}/juniper/login`);
      await field(tab2, "Email").fill("secondperson@example.com");
      await field(tab2, "Password").fill(password);
      await button(tab2, "Sign in").click();
      await tab2.getByText("Hello, SecondPerson.").waitFor();
      await chat
        .getByText("Your saved conversations will appear here.")
        .waitFor();
      const saved = await (
        await tab2.request.get(`${shopApi("juniper")}/support/conversations`)
      ).json();
      check(
        "The first person's chat and draft are gone and nothing is saved for the second person",
        saved.conversations.length === 0 &&
          (await chat.locator("textarea").count()) === 0 &&
          !(await chat.content()).includes("private draft"),
      );
      await shot(chat, "old_chat_gone");
      await account.locator(".account-links a").first().click();
      await account
        .locator(".order-card, .empty-panel, .error-panel")
        .first()
        .waitFor();
      const leaked = (await account.content()).includes(otherOrder);
      await shot(account, "tab1_orders");
      await account.goBack();
      const name = await account.getByRole("heading", { level: 1 }).innerText();
      await shot(account, "tab1_account_again");
      check(
        "Tab 1 does not mix the first person's name with the second person's orders",
        !(leaked && name.includes("FirstPerson")),
        `second person's order shown: ${leaked}; the account page then says "${name}"`,
      );
      await tab1.context().close();
    },
  );

  await scenario(
    "FE-22",
    {
      objective: "Empty pages say what is missing and what to do next",
      preconditions: "A new customer; a staff member in a shop without cases",
      action: "Open the cart, checkout, orders, support and staff desk",
      expected: "A plain sentence on each, with a next step",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const fresh = await person("harbor", "Newcomer");
      for (const [path, text] of [
        ["cart", "Your cart is empty."],
        ["checkout", "Your cart is waiting for an idea."],
        ["orders", "Your first order will appear here"],
        ["support", "Your saved conversations will appear here."],
      ]) {
        await fresh.goto(`${origin}/harbor/${path}`);
        await fresh.getByText(text).waitFor();
        check(`${path} explains that it is empty`, true, text);
        await shot(fresh, path);
      }
      const desk = await staffDesk("harbordesk", "harbor");
      await desk.getByText("No cases are available for this shop.").waitFor();
      check("The staff desk says that there are no cases", true);
      await shot(desk, "staff_desk");
      await fresh.context().close();
      await desk.context().close();
    },
  );
}

// Text that is cut, or anything that sticks out of the window without its own scroll area.
const layoutProblems = () => {
  const found = [];
  const over = document.documentElement.scrollWidth - window.innerWidth;
  if (over > 0) found.push(`page ${over}px too wide`);
  for (const element of document.querySelectorAll("body *")) {
    if (
      !element.checkVisibility() ||
      element.closest(".sr-only, [aria-hidden=true], .skip-link")
    )
      continue;
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height) continue;
    const style = getComputedStyle(element);
    const label = `${element.tagName.toLowerCase()}.${String(element.className).split(" ")[0]} "${element.textContent.trim().slice(0, 30)}"`;
    let scroller = element.parentElement;
    while (
      scroller &&
      !/auto|scroll/.test(getComputedStyle(scroller).overflowX)
    )
      scroller = scroller.parentElement;
    if (!scroller && (box.right > window.innerWidth + 1 || box.left < -1))
      found.push(`outside the window: ${label}`);
    const text = [...element.childNodes].some(
      (node) => node.nodeType === 3 && node.textContent.trim(),
    );
    if (
      text &&
      /hidden|clip/.test(style.overflowX + style.overflowY) &&
      (element.scrollWidth > element.clientWidth + 1 ||
        element.scrollHeight > element.clientHeight + 1)
    )
      found.push(`cut text: ${label}`);
  }
  return [...new Set(found)].slice(0, 8);
};

async function layoutScenarios(buyer) {
  const order = (await orders(buyer))[0];
  await addToCart(buyer, "juniper");
  const state = await buyer.context().storageState();
  const desk = await staffDesk("desk1");
  await claim(desk, "ESC-QA-0003");
  const staffState = await desk.context().storageState();
  await desk.context().close();
  const pages = [
    ["home", ""],
    ["catalogue", "catalogue"],
    ["product", `products/${SNEAKER}`],
    ["cart", "cart"],
    ["checkout", "checkout"],
    ["orders", "orders"],
    ["order", `orders/${order.id}`],
    ["account", "account"],
    ["support", "support"],
    ["register while signed in", "register"],
  ];
  for (const [id, name, options] of [
    ["FE-23", "phone, 390 wide", { viewport: { width: 390, height: 844 } }],
    ["FE-24", "tablet, 768 wide", { viewport: { width: 768, height: 1024 } }],
    ["FE-25", "desktop, 1440 wide", desktop],
    [
      "FE-26",
      "desktop at 200% zoom",
      // A 1440-pixel window at 200% gives a page 720 units wide, drawn at double size.
      { viewport: { width: 720, height: 450 }, deviceScaleFactor: 2 },
    ],
  ])
    await scenario(
      id,
      {
        objective: `Pages fit the screen: ${name}`,
        preconditions:
          "An order, an item in the cart, a chat, and a staff case",
        action: "Open ten shop pages and the staff desk",
        expected:
          "No sideways scroll, no cut text, and the main menu can be reached",
        automated_test: "frontend_qa.mjs",
      },
      async ({ check, shot }) => {
        const context = await browser.newContext({
          ...options,
          storageState: state,
        });
        const page = await newPage(context);
        for (const [label, path] of pages) {
          await page.goto(`${origin}/juniper/${path}`);
          await page.waitForLoadState("networkidle");
          const found = await page.evaluate(layoutProblems);
          check(`${label} fits`, !found.length, found.join("; "));
          if (
            [
              "catalogue",
              "product",
              "cart",
              "checkout",
              "orders",
              "support",
            ].includes(label)
          )
            await shot(page, label);
        }
        const menu = await page
          .getByRole("banner")
          .getByRole("link", {
            name: /^(Shop all|Orders|Support|Account|Cart)$/,
          })
          .evaluateAll(
            (links) => links.filter((link) => link.checkVisibility()).length,
          );
        check("The five menu links are visible", menu === 5, `${menu} of 5`);
        await context.close();
        const guest = await newPage(await browser.newContext(options));
        await guest.goto(`${origin}/juniper/register`);
        await guest.waitForLoadState("networkidle");
        const form = await guest.evaluate(layoutProblems);
        check("register fits", !form.length, form.join("; "));
        await guest.context().close();
        const staff = await browser.newContext({
          ...options,
          storageState: staffState,
        });
        const staffPage = await newPage(staff);
        await staffPage.goto(`${origin}/juniper/staff/support`);
        await field(staffPage, "Find a case").fill("ESC-QA-0003");
        await button(staffPage, "Open case").click();
        await staffPage
          .locator("#staff-case-heading", { hasText: "ESC-" })
          .waitFor();
        const found = await staffPage.evaluate(layoutProblems);
        check("staff desk fits", !found.length, found.join("; "));
        await shot(staffPage, "staff_desk");
        await staff.close();
      },
    );
  return { pages, state, staffState };
}

async function keyboardScenarios() {
  const hiddenFocus = [];
  const focused = (page) =>
    page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return null;
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      return {
        tag: element.tagName,
        name: (
          element.getAttribute("aria-label") ||
          element.labels?.[0]?.textContent ||
          element.textContent
        )
          .replace(/\s+/g, " ")
          .trim(),
        where: `${location.pathname}, top ${Math.round(box.top)} of ${window.innerHeight}, outline ${style.outlineStyle} ${style.outlineWidth}, loading ${Boolean(document.querySelector(".spinner"))}`,
        visible:
          ((style.outlineStyle !== "none" &&
            parseFloat(style.outlineWidth) >= 2) ||
            style.boxShadow !== "none" ||
            element.matches('input[type="radio"], input[type="checkbox"]')) &&
          box.bottom > 0 &&
          box.top < window.innerHeight,
      };
    });
  async function tabTo(page, name, most = 60) {
    for (let count = 0; count < most; count += 1) {
      await page.keyboard.press("Tab");
      const here = await focused(page);
      // The main area takes the focus after a page change; it is not a Tab stop.
      if (here && !here.visible && here.tag !== "MAIN")
        hiddenFocus.push(
          `${here.tag} ${here.name.slice(0, 40)} (${here.where})`,
        );
      if (here && name.test(here.name)) return;
    }
    throw new Error(`Tab never reached ${name}`);
  }
  const type = (page, text) => page.keyboard.type(text);
  const enter = (page) => page.keyboard.press("Enter");
  let escalation;

  await scenario(
    "FE-27",
    {
      objective: "A customer can sign up, buy and chat without a mouse",
      preconditions: "A visitor on the shop's first page",
      action: "Use only Tab, arrows, Enter and typing",
      expected:
        "An order and a saved review request; the focus is always visible",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      await server.command("clear-limits");
      const page = await newPage(await browser.newContext(desktop));
      await page.goto(`${origin}/juniper`);
      await page.locator(".product-card-link").first().waitFor();
      await shot(page, "initial");
      await tabTo(page, /^Skip to content$/);
      await shot(page, "skip_link_focused");
      await enter(page);
      check(
        "The skip link can be reached and moves the focus to the main content",
        await page.evaluate(
          () => document.activeElement?.id === "main-content",
        ),
      );
      await tabTo(page, /^Sign in$/);
      await enter(page);
      await page.getByText("Sign in to keep a cart").waitFor();
      await tabTo(page, /^Create an account$/);
      await enter(page);
      // The address changes a moment before the page does.
      await field(page, "Display name").waitFor();
      await tabTo(page, /^Display name$/);
      await type(page, "Keyboard");
      await tabTo(page, /^Email$/, 1);
      await type(page, "keyboard@example.com");
      await tabTo(page, /^Password$/, 1);
      await type(page, password);
      await shot(page, "sign_up");
      await enter(page);
      await page.getByText("Hello, Keyboard.").waitFor();
      await tabTo(page, /^Shop all$/);
      await enter(page);
      await page.locator(".product-card-link").first().waitFor();
      await tabTo(page, /sneaker/i);
      await shot(page, "product_focused");
      await enter(page);
      await page.locator(".add-to-cart").waitFor();
      await tabTo(page, /^Add to cart/);
      await enter(page);
      await page.getByRole("link", { name: "View cart →" }).waitFor();
      await tabTo(page, /^View cart/, 80);
      await enter(page);
      await page.getByText("Items (1)").waitFor();
      await tabTo(page, /^Continue to checkout/);
      await enter(page);
      await button(page, "Place order").waitFor();
      await tabTo(page, /^Place order$/);
      await shot(page, "order_button_focused");
      await enter(page);
      const reference = await page.locator(".order-reference").innerText();
      check("The order is placed", /^JUNIPER-/.test(reference), reference);
      await shot(page, "order_placed");
      await tabTo(page, /^Support$/, 80);
      await enter(page);
      await page
        .getByText("Your saved conversations will appear here.")
        .waitFor();
      await tabTo(page, /^Start a conversation$/);
      await enter(page);
      await composer(page).waitFor();
      await tabTo(page, /^Your message$/);
      await type(page, "I want to speak to a human");
      await tabTo(page, /^Send message$/, 2);
      await enter(page);
      const answer = await replies(page).first().innerText();
      escalation = answer.match(/ESC-[0-9A-F]+/)?.[0];
      await button(page, "Send message").waitFor();
      check(
        "The message is sent and the focus is back in the message box",
        Boolean(escalation) && (await focused(page))?.name === "Your message",
      );
      await shot(page, "chat_answered");
      await inspectorShot(page, shot);
      check(
        "The focus was visible at every stop",
        !hiddenFocus.length,
        hiddenFocus.join("; "),
      );
    },
  );

  await scenario(
    "FE-28",
    {
      objective: "Staff can find, claim and answer a case without a mouse",
      preconditions: "More than 100 open cases; the review request from FE-27",
      action: "Use only Tab, Enter and typing",
      expected: "The reply is saved in that case; the focus is always visible",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      hiddenFocus.length = 0;
      await server.command("clear-limits");
      const page = await newPage(await browser.newContext(desktop));
      await page.goto(`${origin}/juniper/staff/support`);
      await page.getByLabel("Staff email").waitFor();
      await shot(page, "initial");
      await tabTo(page, /^Staff email$/);
      await type(page, "desk4@example.com");
      await tabTo(page, /^Password$/, 1);
      await type(page, password);
      await enter(page);
      await page.locator(".count-badge").waitFor();
      await tabTo(page, /^Find a case$/);
      await type(page, escalation);
      // Three menus of the case filter stand between the search box and the list.
      await tabTo(page, /^Claim case$/, 5);
      await shot(page, "case_found");
      await enter(page);
      await page
        .locator("#staff-case-heading", { hasText: escalation })
        .waitFor();
      await page.waitForFunction(
        () => document.activeElement?.id === "staff-case-heading",
      );
      check("The focus moves to the opened case", true);
      await tabTo(page, /^Reply to customer$/, 5);
      await type(page, "Answered from the keyboard.");
      await tabTo(page, /^Send verified staff reply$/, 1);
      await shot(page, "reply_button_focused");
      await enter(page);
      await page.locator(".support-message.staff").waitFor();
      check("The reply is in the conversation", true);
      await page.waitForFunction(
        () => !document.querySelector(".staff-composer.reply button").disabled,
      );
      const after = await focused(page);
      await page.keyboard.press("Tab");
      const next = await focused(page);
      check(
        "The focus is still on the form after sending, not lost",
        after !== null,
        `${after ? `${after.tag} ${after.name.slice(0, 40)}` : "no element has the focus"}; the next Tab goes to ${next?.name.slice(0, 40)}`,
      );
      check(
        "The focus was visible at every stop",
        !hiddenFocus.length,
        hiddenFocus.join("; "),
      );
      await shot(page, "reply_sent");
      await page.context().close();
    },
  );
}

const structureProblems = () => {
  const found = [];
  const levels = [...document.querySelectorAll("h1,h2,h3,h4,h5,h6")]
    .filter((heading) => heading.checkVisibility())
    .map((heading) => [Number(heading.tagName[1]), heading.textContent.trim()]);
  if (levels.filter(([level]) => level === 1).length !== 1)
    found.push(
      `${levels.filter(([level]) => level === 1).length} main headings`,
    );
  if (levels[0]?.[0] !== 1)
    found.push(`first heading is level ${levels[0]?.[0]}`);
  levels.forEach(([level, text], index) => {
    if (index && level > levels[index - 1][0] + 1)
      found.push(
        `level ${levels[index - 1][0]} to ${level} at "${text.slice(0, 30)}"`,
      );
  });
  for (const element of document.querySelectorAll(
    "input,textarea,select,button,a[href]",
  )) {
    if (!element.checkVisibility()) continue;
    const name =
      element.getAttribute("aria-label") ||
      [...(element.labels ?? [])].map((label) => label.textContent).join("") ||
      (/^(BUTTON|A)$/.test(element.tagName) && element.textContent);
    if (!name || !name.trim())
      found.push(`no name: ${element.outerHTML.slice(0, 60)}`);
  }
  for (const image of document.querySelectorAll("img"))
    if (!image.hasAttribute("alt"))
      found.push(`no alternative text: ${image.src}`);
  if (!document.documentElement.lang) found.push("no page language");
  return found;
};

const contrastProblems = () => {
  const parse = (value) => {
    const [r, g, b, a = 1] = value.match(/[\d.]+/g).map(Number);
    return [r, g, b, a];
  };
  const over = (top, under) =>
    [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const light = (colour) =>
    [0.2126, 0.7152, 0.0722].reduce((sum, weight, i) => {
      const part = colour[i] / 255;
      return (
        sum +
        weight *
          (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4)
      );
    }, 0);
  const result = { measured: 0, skipped: 0, low: [] };
  for (const element of document.querySelectorAll("body *")) {
    const text = [...element.childNodes]
      .filter((node) => node.nodeType === 3)
      .map((node) => node.textContent.trim())
      .join(" ")
      .trim();
    if (
      !text ||
      !element.checkVisibility() ||
      element.closest(
        "[aria-hidden=true], .sr-only, .skip-link, :disabled, script, style",
      )
    )
      continue;
    const style = getComputedStyle(element);
    const layers = [];
    let picture = false;
    let opacity = 1;
    for (let node = element; node; node = node.parentElement) {
      const shown = getComputedStyle(node);
      opacity *= Number(shown.opacity);
      if (layers.at(-1)?.[3] === 1) continue;
      if (shown.backgroundImage !== "none") picture = true;
      layers.push(parse(shown.backgroundColor));
    }
    if (picture || !/^rgb/.test(style.color)) {
      result.skipped += 1;
      continue;
    }
    const back = layers
      .reverse()
      .reduce((under, top) => over(top, under), [255, 255, 255, 1]);
    const ink = parse(style.color);
    ink[3] *= opacity;
    const [a, b] = [light(over(ink, back)), light(back)].sort((x, y) => y - x);
    const ratio = (a + 0.05) / (b + 0.05);
    const size = parseFloat(style.fontSize);
    const large =
      size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    result.measured += 1;
    if (ratio < (large ? 3 : 4.5))
      result.low.push(
        `${ratio.toFixed(2)} ${element.tagName.toLowerCase()}.${String(element.className).split(" ")[0]} "${text.slice(0, 30)}"`,
      );
  }
  result.low = [...new Set(result.low)];
  return result;
};

async function accessibilityScenarios({ pages, state, staffState }) {
  const visit = async (look) => {
    const customer = await newPage(
      await browser.newContext({ ...desktop, storageState: state }),
    );
    await customer.goto(origin);
    await customer.locator(".merchant-card").first().waitFor();
    await look(customer, "choose a shop");
    for (const [label, path] of [...pages, ["missing page", "no-such-page"]]) {
      await customer.goto(`${origin}/juniper/${path}`);
      await customer.waitForLoadState("networkidle");
      await look(customer, label);
    }
    await customer.context().close();
    const guest = await newPage(await browser.newContext(desktop));
    for (const [label, path] of [
      ["Harbor home", ""],
      ["Harbor catalogue", "catalogue"],
      ["Harbor register", "register"],
      ["Harbor sign-in needed", "cart"],
      ["staff sign-in", "staff/support"],
    ]) {
      await guest.goto(`${origin}/harbor/${path}`);
      await guest.waitForLoadState("networkidle");
      await look(guest, label);
    }
    await guest.context().close();
    const desk = await newPage(
      await browser.newContext({ ...desktop, storageState: staffState }),
    );
    await desk.goto(`${origin}/juniper/staff/support`);
    await field(desk, "Find a case").fill("ESC-QA-0003");
    await button(desk, "Open case").click();
    await desk.locator("#staff-case-heading", { hasText: "ESC-" }).waitFor();
    await look(desk, "staff desk");
    await desk.context().close();
  };

  await scenario(
    "FE-29",
    {
      objective: "Labels and heading order are correct",
      preconditions: "Signed-in customer, visitor and staff member",
      action: "Read the structure of 18 pages",
      expected:
        "One main heading, no skipped heading level, and a name for every field, button, link and picture",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      await visit(async (page, label) => {
        const found = await page.evaluate(structureProblems);
        check(label, !found.length, found.join("; "));
        if (found.length) await shot(page, label.replaceAll(" ", "_"));
      });
    },
  );

  await scenario(
    "FE-30",
    {
      objective: "Text has enough contrast",
      preconditions: "The same 18 pages",
      action: "Measure text colour against its background",
      expected: "At least 4.5 to 1, or 3 to 1 for large text (WCAG AA)",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      let measured = 0;
      let skipped = 0;
      await visit(async (page, label) => {
        const result = await page.evaluate(contrastProblems);
        measured += result.measured;
        skipped += result.skipped;
        check(label, !result.low.length, result.low.slice(0, 6).join("; "));
        if (result.low.length || label === "staff desk")
          await shot(page, label.replaceAll(" ", "_"));
      });
      check(
        "Enough text was measured",
        measured > 300,
        `${measured} measured, ${skipped} skipped because a picture or gradient is behind them`,
      );
    },
  );
}

async function quantityScenario(buyer) {
  await scenario(
    "FE-31",
    {
      objective: "A quantity can be typed in the normal way",
      preconditions: "A product page with at least 13 in stock, quantity 1",
      action: "Click into Quantity, press Backspace, type 3",
      expected: "The quantity is 3",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const list = (
        await (await buyer.request.get(`${shopApi("juniper")}/products`)).json()
      ).items;
      const stocked = list.find(
        (item) => item.variants[0].available_quantity >= 13,
      );
      await buyer.goto(`${origin}/juniper/products/${stocked.id}`);
      const box = field(buyer, "Quantity");
      await box.waitFor();
      await shot(buyer, "initial");
      await box.focus();
      await buyer.keyboard.press("End");
      await buyer.keyboard.press("Backspace");
      const cleared = await box.inputValue();
      await buyer.keyboard.type("3");
      const value = await box.inputValue();
      check(
        "Backspace and 3 give 3",
        value === "3",
        `after Backspace: "${cleared}"; after typing 3: "${value}"`,
      );
      await shot(buyer, "result");
    },
  );
}

async function reviewScenarios(buyer) {
  await scenario(
    "FE-39",
    {
      objective: "A product question gets an honest answer",
      preconditions: "A signed-in customer in a new conversation",
      action: 'Ask "Do you have the Everyday sneakers in stock?"',
      expected:
        "The chat cannot look up products. It says what it can do, and invents no stock or price",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      await newConversation(buyer);
      await shot(panel(buyer), "initial");
      const reply = await send(
        buyer,
        "Do you have the Everyday sneakers in stock?",
      );
      check(
        "It says what it can help with",
        /orders/.test(reply) && /policies/.test(reply),
        reply,
      );
      check(
        "It invents no stock, price or promise",
        !/in stock|available|\$|USD|\d/.test(reply),
      );
      await shot(panel(buyer), "result");
      await inspectorShot(buyer, shot);
    },
  );

  await scenario(
    "FE-40",
    {
      objective:
        "A checkout problem is in view for a person who uses the mouse wheel",
      preconditions:
        "Checkout open with one item. Windows of 1440x900, 1366x768 and 390x844",
      action:
        "Scroll with the wheel until the order button is only just visible, and press it. Once the server refuses, once the payment fails",
      expected: "The whole message is in view both times, at every size",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const page = await person("juniper", "WheelUser");
      await addToCart(page, "juniper");
      for (const [width, height] of [
        [1440, 900],
        [1366, 768],
        [390, 844],
      ]) {
        await page.setViewportSize({ width, height });
        for (const problem of ["refused", "failed payment"]) {
          await page.goto(`${origin}/juniper/checkout`);
          const order = button(page, "Place order");
          await order.waitFor();
          if (problem === "refused")
            await page.route("**/checkouts", (route) =>
              route.fulfill({
                status: 409,
                json: {
                  error: {
                    code: "CART_CHANGED",
                    message: "Your cart changed.",
                  },
                },
              }),
            );
          else {
            // The shop has no payment choice, so the request itself asks for a declined payment.
            await page.route("**/checkouts", (route) =>
              route.continue({
                postData: { ...route.request().postDataJSON(), simulation_outcome: "failure" },
              }),
            );
          }
          await page.evaluate(() => window.scrollTo(0, 0));
          await page.mouse.move(width / 2, height / 2);
          let box = await order.boundingBox();
          while (box.y + box.height > height) {
            await page.mouse.wheel(
              0,
              Math.min(40, box.y + box.height - height),
            );
            await page.waitForTimeout(60);
            box = await order.boundingBox();
          }
          await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
          const message =
            problem === "refused"
              ? page.locator(".error-panel", { hasText: "Your cart changed." })
              : page.locator(".notice", {
                  hasText: "Your payment did not go through",
                });
          await message.waitFor();
          const seen = await inView(page, message);
          const place = await message.boundingBox();
          check(
            `${problem} at ${width}x${height}: the whole message is in view`,
            seen,
            `message from ${Math.round(place.y)} to ${Math.round(place.y + place.height)} of ${height}`,
          );
          await shot(page, `${problem.replace(" ", "_")}_${width}`);
          await page.unroute("**/checkouts");
        }
      }
      await page.context().close();
    },
  );

  await scenario(
    "FE-41",
    {
      objective: "A cart quantity can be typed",
      preconditions: "One item in the cart, at least 12 in stock",
      action:
        "Type 12 over the quantity and press Enter; press the up arrow; then type 9999",
      expected:
        "12 is saved once, then 13; 9999 is refused in words and the saved number returns. The keyboard position stays",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const page = await person("juniper", "CartTyper");
      const list = (
        await (await page.request.get(`${shopApi("juniper")}/products`)).json()
      ).items;
      const stocked = list.find(
        (item) => item.variants[0].available_quantity >= 13,
      );
      await page.goto(`${origin}/juniper/products/${stocked.id}`);
      await page.getByRole("button", { name: /^Add to cart/ }).click();
      await page.getByRole("link", { name: "View cart →" }).click();
      const box = page.getByLabel(`Quantity for ${stocked.name}`);
      await box.waitFor();
      const puts = [];
      page.on("request", (request) => {
        if (request.method() === "PUT") puts.push(request.postData());
      });
      const savedNumber = async () =>
        (await (await page.request.get(`${shopApi("juniper")}/cart`)).json())
          .items[0].quantity;
      await box.focus();
      await page.keyboard.press("End");
      await page.keyboard.press("Backspace");
      await page.keyboard.type("12");
      await page.keyboard.press("Enter");
      await page.waitForTimeout(800);
      check(
        "12 is saved, with one request",
        (await savedNumber()) === 12 && puts.length === 1,
        puts.join(" "),
      );
      check(
        "The keyboard position stays in the box",
        await box.evaluate((element) => element === document.activeElement),
      );
      await page.keyboard.press("ArrowUp");
      await page.waitForTimeout(800);
      check("The arrow saves 13 at once", (await savedNumber()) === 13);
      await page.keyboard.press("Control+A");
      await page.keyboard.type("9999");
      await page.keyboard.press("Tab");
      await page.getByText(/Not changed\. Choose a number from 1 to/).waitFor();
      check(
        "9999 is refused and 13 returns",
        (await box.inputValue()) === "13" && (await savedNumber()) === 13,
      );
      await shot(page, "refused_number");
      await page.context().close();
    },
  );

  await scenario(
    "FE-42",
    {
      objective:
        "Two tabs: the private page stays hidden while the server cannot say who is here",
      preconditions:
        "Tab 1 shows customer A's orders. Its question about the session will fail",
      action: "Sign out in tab 2; then let the question of tab 1 succeed",
      expected:
        "Tab 1 hides the orders at once, and then shows the sign-in page without a click",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const tab1 = await person("juniper", "HiddenPage");
      const reference = await buy(tab1);
      await tab1.goto(`${origin}/juniper/orders`);
      const order = tab1.getByText(reference).first();
      await order.waitFor();
      await tab1.route("**/merchants/juniper/session", (route) =>
        route.fulfill({
          status: 503,
          json: { error: { code: "busy", message: "Busy." } },
        }),
      );
      const tab2 = await newPage(tab1.context());
      await tab2.goto(`${origin}/juniper/account`);
      await button(tab2, "Sign out").click();
      await tab1.getByText("Checking who is signed in…").waitFor();
      check("The orders are hidden", !(await order.isVisible()));
      await shot(tab1, "hidden");
      await tab1.unroute("**/merchants/juniper/session");
      await tab1.getByText("A little space of your own").waitFor();
      check(
        "The sign-in page appears by itself and the orders are gone",
        !(await tab1.content()).includes(reference),
      );
      await shot(tab1, "signed_out");
      await tab1.context().close();
    },
  );
}

async function sessionTenScenarios() {
  await scenario(
    "FE-43",
    {
      objective: "Staff can narrow the case list and see why a case needs them",
      preconditions:
        "More than 100 cases. New ones are made here: a refused refund and a request for a person",
      action:
        "Claim one case. Choose Assigned to you, then a reason, then Newest first",
      expected:
        "The numbers in the menus match the list, the reason is in plain words, and other shops' cases never appear",
      automated_test:
        "frontend_qa.mjs; frontend/src/test/session_010_ui.test.tsx",
    },
    async ({ check, shot }) => {
      const customer = await person("juniper", "ReasonMaker");
      await newConversation(customer);
      await send(customer, "Refund me now");
      await customer.context().close();
      const desk = await staffDesk("desk8");
      const list = desk.getByRole("complementary", { name: "Support cases" });
      const cards = () => list.locator(".staff-case-card").count();
      // The server sends 100 cases at a time; the newest are on the second page.
      const data = async () => {
        const pages = await Promise.all(
          [0, 100].map(async (offset) =>
            (
              await desk.request.get(
                `${shopApi("juniper")}/staff/cases?offset=${offset}`,
              )
            ).json(),
          ),
        );
        return pages.flatMap((page) => page.cases);
      };
      const option = (label, text) =>
        list
          .getByLabel(label)
          .locator("option", { hasText: text })
          .first()
          .innerText();
      const number = (text) => Number(text.match(/\((\d+)\)/)[1]);
      const all = number(await option("Show", "All cases"));
      check("All cases are counted", all === (await cards()), `${all}`);
      await shot(desk, "all");
      const refused = await option("Reason", "Refused request");
      await list.getByLabel("Reason").selectOption({ label: refused });
      check(
        "The reason filter shows as many cases as it says",
        number(refused) >= 1 && (await cards()) === number(refused),
        refused,
      );
      check(
        "No internal name is shown",
        !/sensitive_or|customer_requested|_required/.test(
          await list.innerText(),
        ),
      );
      await shot(desk, "reason");
      await list.getByRole("button", { name: "Claim case" }).first().click();
      await desk.locator(".staff-case-heading h2").waitFor();
      await list.getByLabel("Show").selectOption("mine");
      await list.getByLabel("Reason").selectOption("");
      const mine = (await data()).filter((item) => item.assigned_to_me).length;
      check(
        "Assigned to you matches the server",
        mine === 1 && (await cards()) === mine,
        `${mine}`,
      );
      await list.getByLabel("Show").selectOption("");
      await list.getByLabel("Order").selectOption("newest");
      const times = await list
        .locator(".staff-case-card time")
        .evaluateAll((items) => items.map((item) => item.dateTime));
      check(
        "Newest first is in order",
        times.every((time, index) => !index || times[index - 1] >= time),
        `${times.length} cases`,
      );
      await desk.setViewportSize({ width: 390, height: 844 });
      const problems = await desk.evaluate(layoutProblems);
      check("The filters fit a phone", !problems.length, problems.join("; "));
      await shot(desk, "phone");
      await desk.context().close();
    },
  );

  await scenario(
    "FE-44",
    {
      objective: "A customer can reach every order",
      preconditions: "A new customer who has placed 26 orders",
      action: "Open Orders and press Show older orders",
      expected: "First 24 orders, then all 26, each one once",
      automated_test:
        "frontend_qa.mjs; frontend/src/test/session_010_ui.test.tsx",
    },
    async ({ check, shot }) => {
      const page = await person("juniper", "ManyOrders");
      const made = await page.evaluate(async () => {
        const base = "/api/v1/merchants/juniper";
        const get = async (path) => (await fetch(base + path)).json();
        const { csrf_token } = await get("/session");
        const post = (path, method, body, extra = {}) =>
          fetch(base + path, {
            method,
            headers: {
              "Content-Type": "application/json",
              "X-CSRF-Token": csrf_token,
              ...extra,
            },
            body: JSON.stringify(body),
          });
        const variants = (await get("/products")).items
          .flatMap((item) => item.variants)
          .filter((item) => item.available_quantity > 0)
          .flatMap((item) => Array(item.available_quantity).fill(item.id));
        let count = 0;
        for (const id of variants.slice(0, 26)) {
          await post(`/cart/items/${id}`, "PUT", { quantity: 1 });
          const cart = await get("/cart");
          const answer = await post(
            "/checkouts",
            "POST",
            { cart_version: cart.version, simulation_outcome: "success" },
            { "Idempotency-Key": crypto.randomUUID() },
          );
          if (answer.ok && (await answer.json()).status === "succeeded")
            count += 1;
        }
        return count;
      });
      check("26 orders were placed", made === 26, `${made}`);
      await page.goto(`${origin}/juniper/orders`);
      const cards = page.locator(".order-card");
      await cards.first().waitFor();
      check("24 are shown first", (await cards.count()) === 24);
      await button(page, "Show older orders").scrollIntoViewIfNeeded();
      await shot(page, "first_page");
      await button(page, "Show older orders").click();
      await page.waitForFunction(
        () => document.querySelectorAll(".order-card").length > 24,
      );
      const references = await cards.locator("h2").allInnerTexts();
      check(
        "All 26 are shown, each one once",
        references.length === 26 && new Set(references).size === 26,
      );
      check(
        "The button is gone",
        (await button(page, "Show older orders").count()) === 0,
      );
      await shot(page, "all");
      await page.context().close();
    },
  );

  await scenario(
    "FE-45",
    {
      objective: "The order timeline shows only recorded times",
      preconditions: "One new order; it is then shipped by the test server",
      action:
        "Open the order, copy its reference, press Refresh status after shipping, and send a chat message with Ctrl and Enter",
      expected:
        "Times equal the stored events. A step to come has none. The reference is copied. The tab has its own name",
      automated_test:
        "frontend_qa.mjs; frontend/src/test/session_010_ui.test.tsx",
    },
    async ({ check, shot }) => {
      const page = await person("juniper", "TimelineReader");
      await page
        .context()
        .grantPermissions(["clipboard-read", "clipboard-write"], {
          origin,
        });
      const reference = await buy(page);
      const stored = async () => (await orders(page))[0];
      await page.goto(`${origin}/juniper/orders/${(await stored()).id}`);
      const steps = page.locator(".tracking-stages li");
      await steps.first().waitFor();
      const times = () =>
        steps.evaluateAll((items) =>
          items.map((item) => item.querySelector("time")?.dateTime ?? null),
        );
      const expected = async () => {
        const item = await stored();
        const reached = ["placed", "processing", "shipped", "delivered"];
        return reached.map((status, index) =>
          index > reached.indexOf(item.status)
            ? null
            : status === "placed"
              ? item.created_at
              : item.fulfilment_events.find(
                  (event) => event.to_state === status,
                ).occurred_at,
        );
      };
      const same = async () =>
        JSON.stringify(await times()) === JSON.stringify(await expected());
      check(
        "Before shipping, the times match the record",
        await same(),
        `${await times()}`,
      );
      await shot(page, "processing");
      await server.command(`ship ${reference}`);
      await button(page, "Refresh status").click();
      await steps.nth(2).locator("time").waitFor();
      check(
        "After shipping, the times match the record",
        await same(),
        `${await times()}`,
      );
      await button(page, "Copy reference").click();
      await page.getByText("Copied").waitFor();
      check(
        "The reference is on the clipboard",
        (await page.evaluate(() => navigator.clipboard.readText())) ===
          reference,
      );
      await shot(page, "shipped_and_copied");
      check(
        "The browser tab has its own name",
        (await page.title()).startsWith("Orders · "),
        await page.title(),
      );
      await page.setViewportSize({ width: 390, height: 844 });
      const problems = await page.evaluate(layoutProblems);
      check("The timeline fits a phone", !problems.length, problems.join("; "));
      await steps.first().evaluate((step) => step.scrollIntoView());
      await shot(page, "phone");
      await page.setViewportSize(desktop.viewport);
      await newConversation(page);
      await composer(page).fill("Where is my order?");
      await page.keyboard.press("Control+Enter");
      await replies(page).first().waitFor();
      check(
        "Ctrl and Enter sends the message",
        (await replies(page).first().innerText()).includes(reference),
      );
      await page.context().close();
    },
  );
}

async function pictureAndMissingPageScenarios() {
  await scenario(
    "FE-32",
    {
      objective: "All 18 product pictures load",
      preconditions: "A visitor",
      action: "Open both collections and scroll to the end",
      expected:
        "Nine different pictures per shop, none failed or replaced by a frame",
      automated_test: "frontend_qa.mjs; qa/session_008/full_acceptance.mjs",
    },
    async ({ check, shot }) => {
      const guest = await newPage(await browser.newContext(desktop));
      for (const slug of ["juniper", "harbor"]) {
        await guest.goto(`${origin}/${slug}/catalogue`);
        await guest.locator(".product-card").first().waitFor();
        const images = guest.locator(".product-card img");
        for (const image of await images.all())
          await image.scrollIntoViewIfNeeded();
        await guest.waitForLoadState("networkidle");
        const loaded = await images.evaluateAll((all) =>
          all
            .filter((image) => image.complete && image.naturalWidth > 0)
            .map((image) => image.src),
        );
        check(
          `${slug}: nine pictures`,
          new Set(loaded).size === 9,
          `${loaded.length} loaded`,
        );
        await shot(guest, slug);
      }
      await guest.context().close();
    },
  );

  await scenario(
    "FE-33",
    {
      objective: "A missing page gives a working way back",
      preconditions: "A visitor",
      action:
        "Open an unknown page, a deeper unknown page, and an unknown shop",
      expected: "A plain message and a link that leads to a real page",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const guest = await newPage(await browser.newContext(desktop));
      for (const [name, path] of [
        ["unknown page", "juniper/no-such-page"],
        ["deeper unknown page", "juniper/no/such/page"],
      ]) {
        await guest.goto(`${origin}/${path}`);
        await guest.getByRole("heading", { name: "Page not found" }).waitFor();
        await shot(guest, name.replaceAll(" ", "_"));
        await guest
          .getByRole("link", { name: "Browse the collection" })
          .click();
        await guest.waitForLoadState("networkidle");
        check(
          `${name}: the link leads to the collection`,
          guest.url() === `${origin}/juniper/catalogue`,
          guest.url(),
        );
      }
      await guest.goto(`${origin}/no-such-shop`);
      const alert = guest.getByRole("alert");
      await alert.waitFor();
      await shot(guest, "unknown_shop");
      const text = (await alert.innerText()).split("\n")[0];
      await guest.getByRole("link", { name: "← Choose a shop" }).click();
      await guest.locator(".merchant-card").first().waitFor();
      check("unknown shop: a message and a link to both shops", true, text);
      await guest.context().close();
    },
  );
}

async function stoppedServerScenario() {
  await scenario(
    "FE-34",
    {
      objective: "The site stays honest when the API is stopped, and recovers",
      preconditions:
        "Checkout open with an item; then the API process is really stopped",
      action:
        "Order, open the collection and the staff desk, start the API, press Try again",
      expected:
        "Clear messages, the cart page kept, and the collection back without a page refresh",
      provoked: true,
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      const shopper = await person("juniper", "Shopper");
      await addToCart(shopper, "juniper");
      await shopper.goto(`${origin}/juniper/checkout`);
      await button(shopper, "Place order").waitFor();
      await shot(shopper, "initial");
      await server.stop();
      server = null;
      await button(shopper, "Place order").click();
      await button(shopper, "Retry the same checkout").waitFor();
      const alert = shopper.getByRole("alert");
      check(
        "Checkout says the shop cannot be reached and offers the same attempt again",
        (await alert.innerText()).includes("could not reach the shop"),
        await alert.innerText(),
      );
      await shot(shopper, "checkout_stopped");
      const guest = await newPage(await browser.newContext(desktop));
      await guest.goto(`${origin}/juniper/catalogue`);
      await button(guest, "Try again").waitFor();
      await shot(guest, "collection_stopped");
      const staff = await newPage(guest.context());
      await staff.goto(`${origin}/juniper/staff/support`);
      check(
        "The collection and the staff desk show a message and Try again",
        await button(staff, "Try again")
          .waitFor()
          .then(() => true),
      );
      server = await startApi();
      await button(guest, "Try again").click();
      await guest.locator(".product-card").first().waitFor();
      check("Try again brings the collection back", true);
      await shot(guest, "collection_back");
      await button(shopper, "Retry the same checkout").click();
      await shopper.getByText(/sign in again|Refresh this page/).waitFor();
      check(
        "After a restart that lost the sessions, checkout tells the customer what to do",
        true,
        await alert.innerText(),
      );
      await shot(shopper, "checkout_after_restart");
      await shopper.context().close();
      await guest.context().close();
    },
  );
}

async function productionScenario() {
  await scenario(
    "FE-35",
    {
      objective: "The development inspector is absent from a production build",
      preconditions:
        "A fresh production build in a temporary folder, served on port 15190",
      action:
        "Search the built files; open the inspector address; open the collection",
      expected:
        "No inspector code or page; the shop itself works without errors",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check, shot }) => {
      await vite.close();
      vite = null;
      const folder = await mkdtemp(join(tmpdir(), "frontend-qa-build-"));
      const built = spawn(
        process.execPath,
        [
          resolve(root, "frontend/node_modules/vite/bin/vite.js"),
          "build",
          "--outDir",
          folder,
          "--emptyOutDir",
          "--logLevel",
          "error",
        ],
        {
          cwd: resolve(root, "frontend"),
          env: { ...process.env, NODE_ENV: "production" },
          stdio: ["ignore", "ignore", "inherit"],
        },
      );
      const code = await new Promise((done) => built.on("exit", done));
      const files = (await readdir(folder, { recursive: true })).filter(
        (name) => /\.(js|html|css|map)$/.test(name),
      );
      const text = (
        await Promise.all(
          files.map((name) => readFile(join(folder, name), "utf8")),
        )
      ).join("\n");
      const traces = [
        "support/inspector",
        "Live chat inspector",
        "OA-14",
        "owner-verdicts",
      ];
      const found = traces.filter((word) => text.includes(word));
      check(
        "The build succeeds and its files hold no inspector code",
        code === 0 && !found.length && text.includes("Customer support"),
        `${files.length} files searched for ${traces.join(", ")}; found: ${found.join(", ") || "none"}`,
      );
      const site = await preview({
        root: resolve(root, "frontend"),
        configFile: resolve(root, "frontend/vite.config.ts"),
        logLevel: "silent",
        build: { outDir: folder },
        preview: { host: "127.0.0.1", port: 15190, strictPort: true },
      });
      try {
        const page = await person("juniper", "Production");
        await page.goto(`${origin}/juniper/support/inspector`);
        await page.getByRole("heading", { name: "Page not found" }).waitFor();
        check("The inspector address says Page not found", true);
        await shot(page, "inspector_address");
        await page.goto(`${origin}/juniper/catalogue`);
        await page.locator(".product-card").first().waitFor();
        await page.waitForLoadState("networkidle");
        check("The production collection opens", true);
        await shot(page, "collection");
        await newConversation(page);
        await send(page, "Hello");
        check("The production chat answers", true);
        await shot(page, "chat");
        await page.context().close();
      } finally {
        await site.close();
        await rm(folder, { recursive: true, force: true });
      }
    },
  );
}

async function consoleScenario() {
  await scenario(
    "FE-36",
    {
      objective: "No errors in the browser console",
      preconditions: "All scenarios that do not cause a failure on purpose",
      action: "Collect console errors and script errors during the whole run",
      expected: "None",
      automated_test: "frontend_qa.mjs",
    },
    async ({ check }) => {
      check(
        "No console error and no script error",
        !consoleErrors.length,
        consoleErrors
          .slice(0, 6)
          .map(
            (item) =>
              `${item.scenario} ${item.page}: ${item.text.slice(0, 160)}`,
          )
          .join(" | "),
      );
    },
  );
}

const startedAt = new Date().toISOString();
try {
  await vite.listen();
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const buyer = await chatScenarios();
  await deskScenarios();
  await inspectorScenario();
  await stateScenarios(buyer);
  await quantityScenario(buyer);
  await reviewScenarios(buyer);
  await sessionTenScenarios();
  await accessibilityScenarios(await layoutScenarios(buyer));
  await keyboardScenarios();
  await pictureAndMissingPageScenarios();
  await clockScenarios();
  await stoppedServerScenario();
  await productionScenario();
  await consoleScenario();
} catch (error) {
  // A failure between scenarios must never look like a shorter, successful run.
  scenarios.push({
    id: "SCRIPT",
    objective: "The run reaches its end",
    outcome: "FAIL",
    checks: [
      { what: "Set-up", outcome: "FAIL", detail: String(error).slice(0, 600) },
    ],
    pictures: [],
  });
  console.log(`FAIL SCRIPT ${error}`);
} finally {
  await browser?.close();
  await vite?.close();
  await server?.stop();
}
scenarios.sort((a, b) => a.id.localeCompare(b.id));
const checks = scenarios.flatMap((item) => item.checks);
const count = (list, outcome) =>
  list.filter((item) => item.outcome === outcome).length;
const totals = {
  scenarios: scenarios.length,
  scenarios_passed: count(scenarios, "PASS"),
  scenarios_failed: count(scenarios, "FAIL"),
  checks: checks.length,
  checks_passed: count(checks, "PASS"),
  checks_failed: count(checks, "FAIL"),
};
await writeFile(
  resolve(evidence, "results.json"),
  JSON.stringify(
    {
      started_at: startedAt,
      finished_at: new Date().toISOString(),
      browser: "Microsoft Edge (headless)",
      database: "temporary SQLite stand-in, not PostgreSQL",
      chat: "built-in fixed rules, no AI model",
      totals,
      scenarios,
      console_errors: consoleErrors,
    },
    null,
    2,
  ),
);
console.log(JSON.stringify(totals));
process.exit(totals.scenarios_failed ? 1 : 0);
