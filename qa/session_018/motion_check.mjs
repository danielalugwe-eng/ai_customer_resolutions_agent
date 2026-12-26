// Real-browser check of the Session 018 motion work, on the SQLite stand-in.
// Run from the repository root:  node qa/session_018/motion_check.mjs <evidence folder>
// Starts its own stand-in API (port 18118) and Vite (port 15198) and stops both at the end.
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
const origin = "http://127.0.0.1:15198";
const staffPassword = `Fictional-${randomBytes(12).toString("hex")}`;
const staffEmail = `desk-${randomUUID().slice(0, 8)}@example.com`;
const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  ["-B", "-m", "qa.session_005.serve_standin", "--port", "18118"]
    .concat(["--origin", origin, "--staff", `juniper:${staffEmail}`])
    .concat(["--staff-password-env", "STANDIN_STAFF_PASSWORD"]),
  { cwd: root, env: { ...process.env, STANDIN_STAFF_PASSWORD: staffPassword } },
);
api.stderr.on("data", (chunk) => process.stderr.write(chunk));
await new Promise((done) => createInterface({ input: api.stdout }).once("line", done));
process.env.M1_API_PROXY_TARGET = "http://127.0.0.1:18118";
const vite = await createServer({
  root: resolve(root, "frontend"),
  configFile: resolve(root, "frontend/vite.config.ts"),
  logLevel: "error",
  server: { host: "127.0.0.1", port: 15198, strictPort: true },
});

const results = [];
function check(name, ok, detail = "") {
  results.push({ name, ok: Boolean(ok), detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail === "" ? "" : ` | ${detail}`}`);
}

/** Records every animation that starts, and every layout shift nobody caused by a click. */
function watch() {
  window.seen = [];
  window.seen.push = function (item) {
    window.report(item);
    return Array.prototype.push.call(this, item);
  };
  window.shifts = [];
  for (const type of ["animationstart", "transitionrun"])
    document.addEventListener(type, (event) => {
      const found = event.target
        .getAnimations({ subtree: true })
        .find(
          (item) =>
            (item.animationName ?? item.transitionProperty) === (event.animationName || event.propertyName) &&
            item.effect.target === event.target &&
            (item.effect.pseudoElement ?? "") === event.pseudoElement,
        );
      const timing = found?.effect.getTiming();
      window.seen.push({
        what: event.animationName || event.propertyName,
        on: (event.target.className || event.target.tagName) + event.pseudoElement,
        ms: timing?.duration,
        loop: timing?.iterations === Infinity,
        // Moved by the scroll position (Session 020), so it has no length in time. Its distance is checked instead.
        scrolled:
          event.animationName === "rise" &&
          Boolean(found) &&
          !(found.timeline instanceof DocumentTimeline) &&
          found.effect.getKeyframes()[0].transform === "translateY(16px)",
        props: [...new Set(found?.effect.getKeyframes().flatMap(Object.keys) ?? [])].filter(
          (key) => !["offset", "easing", "composite", "computedOffset"].includes(key),
        ),
      });
    }, true);
  const animate = Element.prototype.animate;
  Element.prototype.animate = function (frames, options) {
    window.seen.push({ what: "page", on: this.id, ms: options.duration, loop: false, props: Object.keys(frames) });
    return animate.call(this, frames, options);
  };
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries())
      if (!entry.hadRecentInput)
        window.shifts.push({
          value: entry.value,
          at: Math.round(entry.startTime),
          nodes: entry.sources.map((source) => source.node?.className || source.node?.nodeName),
        });
  }).observe({ type: "layout-shift", buffered: true });
}

async function journey(browser, tag, reducedMotion, viewport, all) {
  const context = await browser.newContext({
    viewport,
    deviceScaleFactor: 2,
    reducedMotion,
  });
  // Kept here as well, because a page load clears the page's own list.
  await context.exposeBinding("report", (_, item) => all.push(item));
  await context.addInitScript(watch);
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (item) => item.type() === "error" && errors.push(item.text()));
  const shot = (name) => page.screenshot({ path: resolve(evidence, `${name}_${tag}.png`) });
  const shifts = () => page.evaluate(() => window.shifts.splice(0));
  const total = (list) => list.reduce((sum, item) => sum + item.value, 0);

  await page.goto(`${origin}/juniper/register`);
  await page.getByLabel("Display name", { exact: true }).fill("Motion customer");
  await page.getByLabel("Email", { exact: true }).fill(`m-${randomUUID().slice(0, 12)}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill(`Fictional-${randomBytes(8).toString("hex")}!`);
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL("**/juniper/account");
  await page.getByRole("link", { name: "Support", exact: true }).click();
  await page.getByRole("button", { name: "Start a conversation" }).click();
  const box = page.getByRole("textbox", { name: "Your message" });
  const log = page.getByRole("log");

  // Holds the server's answers until the checks have looked, however slow the computer is.
  let release;
  let held;
  const hold = () => (held = new Promise((done) => (release = done)));

  // --- Sending, with the server's answer held back.
  let mode = "answer";
  hold();
  await page.route("**/messages", async (route) => {
    if (mode === "lost") return route.abort();
    await held;
    await route.continue();
  });
  await box.fill("I want to speak to a human");
  const clicked = Date.now();
  await page.getByRole("button", { name: "Send message" }).click();
  await log.getByText("Sending…").waitFor();
  check(`${tag}: own message shows before the server answers`, Date.now() - clicked < 1000, `${Date.now() - clicked} ms`);
  await shot("message_entry_early");
  await page.waitForTimeout(600);
  await shifts();
  await shot("typing_indicator");
  check(
    `${tag}: the sent text and the dots are on the screen`,
    await page.evaluate(() =>
      [".chat-row.customer .support-message-content", ".chat-typing"].every((name) => {
        const box = document.querySelector(name).getBoundingClientRect();
        return box.top >= 0 && box.bottom <= innerHeight;
      }),
    ),
  );
  release();
  const own = await log.locator(".chat-row.customer").elementHandle();
  await log.getByText("Automated assistant").waitFor();
  await page.waitForTimeout(350);
  check(`${tag}: the bubble is the same element after saving`, await own.evaluate((node) => node.isConnected));
  if (reducedMotion !== "reduce")
    check(`${tag}: an entrance cannot replay later`, (await log.locator("li.arriving").count()) === 0);
  const swap = await shifts();
  check(`${tag}: reply replacing the dots shifts nothing outside the chat`, total(swap) < 0.1, JSON.stringify(swap));
  await shot("reply_arrived");

  // --- A lost connection, then a retry.
  mode = "lost";
  await box.fill("Where is my order?");
  await page.getByRole("button", { name: "Send message" }).click();
  await log.getByText("Not confirmed yet").waitFor();
  await page.waitForTimeout(300);
  await shot("not_confirmed");
  mode = "answer";
  await page.getByRole("button", { name: "Retry same message" }).click();
  await log.getByText("Not confirmed yet").waitFor({ state: "detached" });
  await log.getByText("Sending…").waitFor({ state: "detached" });
  check(`${tag}: a retried message appears once`, (await log.locator(".chat-row.customer").count()) === 2);

  // --- Reload with slow answers: skeletons, then history without an entrance.
  hold();
  await page.route("**/support/conversations**", async (route) => {
    await held;
    await route.continue();
  });
  await page.reload();
  await page.locator(".skeleton").first().waitFor();
  await page.waitForTimeout(400);
  await shot("skeleton");
  release();
  await log.getByText("Where is my order?").waitFor();
  await page.waitForTimeout(400);
  const load = await shifts();
  check(`${tag}: loading shifts the layout less than 0.1`, total(load) < 0.1, `${total(load).toFixed(4)} ${JSON.stringify(load)}`);
  await shot("history");
  check(
    `${tag}: history does not animate on load or scroll`,
    await log.evaluate(async (node) => {
      const before = window.seen.filter((item) => item.what === "arrive").length;
      node.scrollTop = 0;
      await new Promise((done) => setTimeout(done, 200));
      return before === 0 && window.seen.filter((item) => item.what === "arrive").length === 0;
    }),
  );

  if (tag === "phone") {
    // --- The size of a 1280 x 1024 screen at 400% zoom.
    await page.setViewportSize({ width: 320, height: 256 });
    const room = await log.evaluate((node) => node.clientHeight);
    check("zoom: messages keep room next to the notice", room >= 100, `${room} px`);
    await log.scrollIntoViewIfNeeded();
    await shot("zoom_400");
    await page.setViewportSize(viewport);
  }

  // --- Page change, card and button feedback.
  await page.getByRole("link", { name: "Shop all" }).click();
  await page.locator(".product-card-link").first().hover();
  await page.waitForTimeout(250);
  await shot("catalogue_hover");

  if (tag === "motion") {
    // --- The staff desk's own message, on the case the customer raised above.
    await page.goto(`${origin}/juniper/staff/support`);
    const claim = page.getByRole("button", { name: "Claim case" }).first();
    const refused = page.getByText("Refresh this page and try again.");
    const signIn = async () => {
      await page.getByLabel("Staff email").fill(staffEmail);
      await page.getByLabel("Password").fill(staffPassword);
      await page.getByRole("button", { name: "Sign in to staff desk" }).click();
      await claim.or(refused).first().waitFor({ timeout: 15000 });
    };
    await signIn();
    // Known in development mode only (SESSION_020/SESSION_RECORD.md): React asks for the
    // session twice, and the sign-in is refused when the first answer arrives last.
    let refusals = 0;
    while (refusals < 3 && (await refused.isVisible())) {
      refusals += 1;
      console.log(`NOTE staff sign-in refused, refreshed the page (${refusals})`);
      // Take out the browser's line about this one refusal, and no other error.
      const line = errors.findIndex((text) => text.includes("status of 403"));
      assert.notEqual(line, -1, "the refusal was not a 403");
      errors.splice(line, 1);
      await page.reload();
      await signIn();
    }
    check(`${tag}: the staff sign-in worked`, await claim.isVisible(), `refused ${refusals} times first`);
    await page
      .getByRole("button", { name: "Claim case" })
      .first()
      .click({ timeout: 15000 })
      .catch(async (reason) => {
        await shot("FAILED_staff_desk");
        throw reason;
      });
    await page.getByLabel("Reply to customer").fill("Hello, I am looking at this now.");
    hold();
    await page.route("**/replies", async (route) => {
      await held;
      await route.continue();
    });
    await page.getByRole("button", { name: "Send verified staff reply" }).click();
    await log.getByText("Sending…").waitFor();
    await page.waitForTimeout(300);
    await shot("staff_sending");
    release();
    await log.getByText("Verified staff reply").waitFor();
    await log.getByText("Sending…").waitFor({ state: "detached" });
    check("motion: a staff reply appears once", (await log.locator(".chat-row.staff").count()) === 1);
  }

  check(`${tag}: no page errors`, errors.filter((text) => !/ERR_FAILED|40[14]/.test(text)).length === 0, errors.join(" / "));
  check(
    `${tag}: no sideways scrolling`,
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await context.close();
}

let browser;
try {
  await vite.listen();
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const all = { motion: [], reduced: [], phone: [] };
  const desktop = { width: 1280, height: 900 };
  await Promise.all([
    journey(browser, "motion", "no-preference", desktop, all.motion),
    journey(browser, "reduced", "reduce", desktop, all.reduced),
    journey(browser, "phone", "no-preference", { width: 390, height: 844 }, all.phone),
  ]);
  const kinds = (list) => [...new Set(list.map((item) => `${item.what} ${item.ms}ms ${item.props}${item.loop ? " loop" : ""}`))];
  console.log("seen with motion:", kinds(all.motion));
  for (const name of ["arrive", "chat-typing", "skeleton-pulse", "page", "transform"])
    check(`motion: ${name} was seen running`, all.motion.some((item) => item.what === name && !String(item.on).includes("::")));
  check("motion: only opacity and transform move", all.motion.every((item) => item.what === "spin" || item.props.every((key) => ["opacity", "transform"].includes(key))));
  // A press or hover that ended before it was measured has no length.
  const unmeasured = all.motion.filter((item) => item.ms === undefined);
  check("motion: nothing but loaders runs 300 ms or longer", all.motion.every((item) => item.loop || item.scrolled || item.ms === undefined || item.ms < 300), `${unmeasured.length} not measured: ${kinds(unmeasured)}`);
  check("reduced: nothing animates at all", all.reduced.length === 0, kinds(all.reduced).join("; "));
} catch (error) {
  check("the journey finished", false, error.stack);
} finally {
  await browser?.close();
  await vite.close();
  api.stdin.write("quit\n");
  await new Promise((done) => api.once("exit", done));
}
await writeFile(resolve(evidence, "motion_check.json"), JSON.stringify(results, null, 2) + "\n");
assert.ok(results.every((item) => item.ok), "some checks failed");
process.exit(0);
