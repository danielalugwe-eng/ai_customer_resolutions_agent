// Real-browser rehearsal of the review fixes, on the SQLite stand-in.
// Run from the repository root:  node qa/session_006/restart_rehearsal.mjs <evidence folder>
// It starts and restarts its own API (port 18106) and Vite (port 15186), and stops both at the end.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";
import { createServer } from "../../frontend/node_modules/vite/dist/node/index.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:15186";
const password = `Fictional-${randomBytes(12).toString("hex")}`;
const results = [];

function record(id, check, passed, detail = "") {
  results.push({ id, check, outcome: passed ? "PASS" : "FAIL", detail });
  console.log(`${passed ? "PASS" : "FAIL"} ${id} ${check} ${detail}`);
}

async function startApi() {
  const staff = ["desk1", "desk2"].flatMap((name) => [
    "--staff",
    `juniper:${name}@example.com`,
  ]);
  const api = spawn(
    resolve(root, "backend/.venv/Scripts/python.exe"),
    [
      "-B",
      "-m",
      "qa.session_005.serve_standin",
      "--port",
      "18106",
      "--origin",
      origin,
      ...staff,
      "--staff-password-env",
      "STANDIN_STAFF_PASSWORD",
    ],
    { cwd: root, env: { ...process.env, STANDIN_STAFF_PASSWORD: password } },
  );
  api.stderr.on("data", (chunk) => process.stderr.write(chunk));
  const exited = new Promise((done) => api.on("exit", done));
  await new Promise((ready, failed) => {
    createInterface({ input: api.stdout }).once("line", ready);
    exited.then(() => failed(new Error("The stand-in stopped early")));
  });
  return async () => {
    api.stdin.write("quit\n");
    await exited;
  };
}

async function register(page, name) {
  await page.goto(`${origin}/juniper/register`);
  await page.getByLabel("Display name", { exact: true }).fill(name);
  await page
    .getByLabel("Email", { exact: true })
    .fill(`${name.toLowerCase()}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL((url) => !url.pathname.endsWith("/register"));
}

async function choose(page, id) {
  await page
    .getByRole("navigation", { name: "Scenarios" })
    .getByRole("button", { name: new RegExp(`^${id}`) })
    .click();
}

async function ask(chat, text) {
  await chat.goto(`${origin}/juniper/support`);
  await chat
    .getByRole("button", { name: "Start a conversation", exact: true })
    .click();
  await chat.getByRole("group", { name: "Example questions" }).waitFor();
  await chat.getByText("Starting…").waitFor({ state: "detached" });
  await chat.getByRole("textbox", { name: "Your message" }).fill(text);
  await chat.getByRole("button", { name: "Send message", exact: true }).click();
  await chat.getByText("Automated assistant").first().waitFor();
}

async function staffSignIn(page, name) {
  await page.getByLabel("Staff email").fill(`${name}@example.com`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in to staff desk" }).click();
  await page
    .getByText(new RegExp(`Signed in as Simulation staff \\(${name}\\)`))
    .waitFor();
}

process.env.M1_API_PROXY_TARGET = "http://127.0.0.1:18106";
const vite = await createServer({
  root: resolve(root, "frontend"),
  configFile: resolve(root, "frontend/vite.config.ts"),
  logLevel: "silent",
  server: { host: "127.0.0.1", port: 15186, strictPort: true },
});
let stopApi = await startApi();
let browser;
try {
  await vite.listen();
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const customer = await browser.newContext();
  const chat = await customer.newPage();
  const inspector = await customer.newPage();
  await register(chat, "Tester");
  await inspector.goto(`${origin}/juniper/support/inspector`);
  await choose(inspector, "OA-14");
  await inspector
    .getByRole("button", { name: "Tag new messages as OA-14" })
    .click();
  await inspector.getByText("New messages are being tagged OA-14.").waitFor();
  await ask(chat, "I want to speak to a human");
  await inspector.getByText("MATCHES EXPECTED", { exact: true }).waitFor();
  await inspector.getByRole("radio", { name: "PASS" }).check();

  await ask(chat, "Hello");
  await inspector.getByText(/Your PASS is out of date/).waitFor();
  record(
    "F5",
    "A newer run that differs marks the recorded PASS out of date",
    true,
    await inspector.getByText(/Your PASS is out of date/).innerText(),
  );
  await inspector.screenshot({ path: resolve(evidence, "f5_out_of_date.png") });
  await ask(chat, "I want to speak to a human");
  await inspector.getByText("(run 3)").waitFor();
  await inspector.getByRole("radio", { name: "FAIL" }).check();
  await inspector.getByRole("radio", { name: "PASS" }).check();

  const staff = await browser.newContext();
  const desk = await staff.newPage();
  await desk.goto(`${origin}/juniper/staff/support`);
  await staffSignIn(desk, "desk1");
  record(
    "F9",
    "Each staff account shows its own name",
    true,
    await desk.getByText(/Signed in as/).innerText(),
  );
  const claim = desk.getByRole("button", { name: "Claim case" });
  await claim.first().waitFor();
  const description = await claim.first().evaluate((button) =>
    button
      .getAttribute("aria-describedby")
      .split(" ")
      .map((id) => document.getElementById(id).textContent)
      .join(" "),
  );
  record(
    "F4",
    "The button description includes the case reference",
    /ESC-[0-9A-F]{32}/.test(description),
    description,
  );
  await claim.first().click();
  const heading = desk
    .locator("#staff-case-heading")
    .filter({ hasText: "ESC-" });
  await heading.waitFor();
  const firstReference = (await heading.innerText()).split(":")[0];

  // Another tab signs in as desk2 while the first tab's account check fails.
  const other = await staff.newPage();
  await other.goto(`${origin}/juniper/staff/support`);
  await other.getByRole("button", { name: "Sign out of staff desk" }).click();
  await staffSignIn(other, "desk2");
  let blocked = 0;
  await desk.route("**/staff/session", (route) => {
    blocked += 1;
    return route.abort();
  });
  await desk.evaluate(() => window.dispatchEvent(new Event("focus")));
  await desk.waitForTimeout(500);
  await desk
    .locator("article", { hasText: firstReference })
    .getByRole("button")
    .click();
  await desk.getByRole("alert").waitFor();
  const mixed =
    (await desk.getByText("Signed in as Simulation staff (desk1)").count()) &&
    (await heading.count());
  record(
    "F2a",
    "No case opens while the account check keeps failing",
    blocked >= 2 && !mixed,
    `${blocked} checks blocked`,
  );
  await desk.unroute("**/staff/session");
  await desk
    .getByText("Signed in as Simulation staff (desk2)")
    .waitFor({ timeout: 8000 });
  record(
    "F2b",
    "The desk switches to the new account by itself once a check succeeds",
    (await heading.count()) === 0,
  );

  await desk.getByRole("button", { name: "Claim case" }).first().click();
  await heading.waitFor();

  // The order the corrected package tells the owner to use: export, then stop the server.
  const reminder = await inspector
    .getByText("Export before you stop the server.")
    .isVisible();
  const download = inspector.waitForEvent("download");
  await inspector.getByRole("button", { name: "Export evidence" }).click();
  const file = resolve(evidence, "export_before_restart.json");
  await (await download).saveAs(file);
  await chat
    .getByRole("textbox", { name: "Your message" })
    .fill("Where is my order?");
  await stopApi();
  stopApi = null;
  await chat.getByRole("button", { name: "Send message", exact: true }).click();
  await chat.getByRole("button", { name: "Retry same message" }).waitFor();
  record(
    "OA-19",
    "With the server stopped, the text is kept and can be retried",
    (await chat.getByRole("textbox", { name: "Your message" }).inputValue()) ===
      "Where is my order?",
  );
  stopApi = await startApi();
  await desk
    .getByText(/Your staff session has ended/)
    .waitFor({ timeout: 75000 });
  record(
    "F3",
    "After the restart the open case leaves the screen without a click",
    (await heading.count()) === 0,
  );

  await chat.getByRole("button", { name: "Retry same message" }).click();
  await chat
    .getByText(/sign in/i)
    .first()
    .waitFor();
  await register(chat, "Tester");
  await inspector.goto(`${origin}/juniper/support/inspector`);
  await choose(inspector, "OA-14");
  const lost = await inspector
    .getByRole("radio", { name: "NOT RUN" })
    .isChecked();
  const exported = JSON.parse(await readFile(file, "utf8")).scenarios.find(
    (item) => item.id === "OA-14",
  );
  assert.ok(exported);
  record(
    "F1",
    "The page loses the result after a restart, and the export made beforehand keeps it",
    reminder &&
      lost &&
      exported.owner_verdict === "PASS" &&
      !exported.owner_verdict_out_of_date &&
      exported.events.length > 0,
    `page: NOT RUN ${lost}; export: ${exported.owner_verdict} for run ${exported.owner_verdict_run}, ${exported.events.length} events`,
  );
} finally {
  await browser?.close();
  await vite.close();
  await stopApi?.();
  await writeFile(
    resolve(evidence, "restart_rehearsal_results.json"),
    JSON.stringify(results, null, 2),
  );
}
const failed = results.filter((item) => item.outcome !== "PASS");
console.log(
  `${results.length - failed.length} of ${results.length} rehearsal checks passed`,
);
process.exit(failed.length ? 1 : 0);
