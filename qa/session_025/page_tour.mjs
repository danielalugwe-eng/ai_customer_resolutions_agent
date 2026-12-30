// Pictures and layout checks of every page, for three screen sizes, in a real browser (Edge)
// on the SQLite stand-in. No real money, data or AI model.
// Build the website first. Run from the repository root:  node qa/session_025/page_tour.mjs <evidence folder>
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";
import { preview } from "../../frontend/node_modules/vite/dist/node/index.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const evidence = resolve(process.argv[2]);
await mkdir(evidence, { recursive: true });
const origin = "http://127.0.0.1:15241";
const password = `Fictional-${randomBytes(9).toString("hex")}`;
const api = spawn(
  resolve(root, "backend/.venv/Scripts/python.exe"),
  [
    "-B", "-m", "qa.session_005.serve_standin", "--port", "18125", "--origin", origin,
    "--staff-password-env", "TOUR_PASSWORD",
    ...["ana", "maria"].flatMap((name) => ["--staff", `juniper:${name}@example.com`]),
  ],
  { cwd: root, env: { ...process.env, TOUR_PASSWORD: password } },
);
api.stderr.on("data", (chunk) => process.stderr.write(chunk));
const lines = createInterface({ input: api.stdout })[Symbol.asyncIterator]();
await lines.next();
const SIZES = {
  desktop: { width: 1280, height: 900 },
  tablet: { width: 820, height: 1180 },
  phone: { width: 390, height: 844 },
};
const results = [];
/** Stock codes are for the shop's own records, not for customers. */
const stockCodes = (page) =>
  page.evaluate(() =>
    /\bSKU\b|\b(?:DEMO|ADD)-[A-Z0-9]+-[A-Z0-9-]+/.test(document.body.innerText) ? ["shows a stock code"] : [],
  );

/** The pages read like a real shop. Pictures and controls have hidden text, so that is read as well. */
const demoWords = (page) =>
  page.evaluate(() => {
    const hidden = [...document.querySelectorAll("[alt], [title], [aria-label], [placeholder]")].flatMap((item) =>
      ["alt", "title", "aria-label", "placeholder"].map((name) => item.getAttribute(name) ?? ""));
    const text = [document.title, document.body.innerText, ...hidden].join("\n");
    return [...new Set(text.match(/[^\n]*(?:\bdemo|demonstration|simulat|fictional|pretend|AI-generated|test data|no real|synthetic|test environment)[^\n]*/gi))]
      .map((line) => `demo wording: ${line.trim().slice(0, 90)}`);
  });

function check(name, problems) {
  results.push({ name, ok: problems.length === 0, problems });
  if (problems.length) console.log(`FAIL ${name}: ${problems.join("; ")}`);
}

/** What a person would notice: sideways scrolling, broken pictures, nameless or tiny controls. */
function faults() {
  const found = [];
  if (document.documentElement.scrollWidth > innerWidth)
    found.push(`page is ${document.documentElement.scrollWidth}px wide in ${innerWidth}px`);
  if (document.querySelectorAll("h1").length !== 1)
    found.push(`${document.querySelectorAll("h1").length} main headings`);
  for (const image of document.images)
    if (image.complete && !image.naturalWidth) found.push(`broken picture ${image.src}`);
  const ids = [...document.querySelectorAll("[id]")].map((item) => item.id);
  const twice = ids.filter((id, index) => ids.indexOf(id) !== index);
  if (twice.length) found.push(`same id twice: ${twice}`);
  for (const control of document.querySelectorAll("a, button, input, select, textarea, summary")) {
    const box = control.getBoundingClientRect();
    if (!box.width || !control.checkVisibility() || control.closest(".skip-link, [hidden]")) continue;
    const name = control.getAttribute("aria-label") || control.getAttribute("aria-labelledby") ||
      control.innerText?.trim() || control.querySelector("img[alt]")?.alt || control.labels?.[0]?.innerText.trim();
    if (!name) found.push(`control without a name: ${control.outerHTML.slice(0, 80)}`);
    if (control.matches("button, .button, select") && box.height < 24)
      found.push(`${name} is only ${Math.round(box.height)}px high`);
  }
  // Text contrast, for text on a plain background (WCAG 2.2 AA).
  const pen = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const rgba = (colour) => {
    pen.clearRect(0, 0, 1, 1);
    pen.fillStyle = colour;
    pen.fillRect(0, 0, 1, 1);
    return [...pen.getImageData(0, 0, 1, 1).data];
  };
  const light = (parts) => {
    const [r, g, b] = parts.map((part) => {
      const value = part / 255;
      return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const low = new Set();
  for (const item of document.querySelectorAll("body *")) {
    const own = [...item.childNodes].some((node) => node.nodeType === 3 && node.data.trim());
    if (!own || !item.checkVisibility({ opacityProperty: true }) || item.closest(".sr-only, .skip-link, :disabled")) continue;
    const style = getComputedStyle(item);
    let behind = item;
    let back = [255, 255, 255, 255];
    let plain = true;
    while (behind) {
      const other = getComputedStyle(behind);
      if (other.backgroundImage !== "none") { plain = false; break; }
      const colour = rgba(other.backgroundColor);
      if (colour[3] === 255) { back = colour; break; }
      if (colour[3] > 0) { plain = false; break; }
      behind = behind.parentElement;
    }
    if (!plain) continue;
    const [one, two] = [light(rgba(style.color).slice(0, 3)), light(back.slice(0, 3))].sort((a, b) => b - a);
    const ratio = (one + 0.05) / (two + 0.05);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5))
      low.add(`contrast ${ratio.toFixed(2)} on "${item.textContent.trim().slice(0, 30)}"`);
  }
  found.push(...low);
  return found;
}

let browser;
let site;
try {
  api.stdin.write("manager juniper maria@example.com\n");
  assert.ok(JSON.parse((await lines.next()).value).ok);
  site = await preview({
    root: resolve(root, "frontend"), configFile: false, logLevel: "error",
    preview: { host: "127.0.0.1", port: 15241, strictPort: true, proxy: { "/api": "http://127.0.0.1:18125" } },
  });
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const errors = [];
  async function visitor() {
    const page = await (await browser.newContext({ viewport: SIZES.desktop, reducedMotion: "reduce" })).newPage();
    page.setDefaultTimeout(10000);
    page.on("pageerror", (error) => errors.push(error.message));
    return page;
  }
  async function look(page, name) {
    for (const [size, viewport] of Object.entries(SIZES)) {
      await page.setViewportSize(viewport);
      // Pictures load when they come into view, so the page is scrolled once.
      await page.evaluate(async () => {
        for (let y = 0; y < document.body.scrollHeight; y += 600) {
          scrollTo(0, y);
          await new Promise((next) => setTimeout(next, 40));
        }
        scrollTo(0, 0);
      });
      await page.waitForLoadState("networkidle");
      check(`${name} ${size}`, [
        ...(await page.evaluate(faults)),
        ...(await demoWords(page)),
        ...(name.startsWith("staff") ? [] : await stockCodes(page)),
      ]);
      await page.screenshot({ path: resolve(evidence, `${name}_${size}.png`), fullPage: true });
    }
    await page.setViewportSize(SIZES.desktop);
  }
  const go = (page, path) => page.goto(origin + path, { waitUntil: "networkidle" });
  const button = (page, name) => page.getByRole("button", { name });

  async function guestPages() {
    const guest = await visitor();
    for (const [name, path] of [
    ["choose_shop", "/"], ["home", "/juniper"], ["home_harbor", "/harbor"],
    ["catalogue", "/juniper/catalogue"], ["sign_in", "/juniper/login"],
    ["register", "/juniper/register"], ["not_found", "/juniper/no/such/page"],
    ]) {
      await go(guest, path);
      await look(guest, name);
    }
  }
  const guestTour = guestPages();
  guestTour.catch(() => {});

  const shopper = await visitor();
  await go(shopper, "/juniper/register");
  await shopper.getByLabel("Display name").fill("Sam Invented");
  await shopper.getByLabel("Email").fill("sam@example.com");
  await shopper.getByLabel("Password").fill(password);
  await button(shopper, "Create account").click();
  await shopper.getByRole("heading", { level: 1, name: /Sam Invented/ }).waitFor();
  await go(shopper, "/juniper/cart");
  await look(shopper, "cart_empty");
  await go(shopper, "/juniper/orders");
  await look(shopper, "orders_empty");
  await go(shopper, "/juniper/catalogue");
  const products = await shopper.locator(".product-card-link").evaluateAll((all) => all.map((item) => item.getAttribute("href")));
  let bought = 0;
  for (const path of products) {
    await go(shopper, path);
    if (!bought) await look(shopper, "product");
    const add = button(shopper, /Add to cart/);
    await add.waitFor();
    if (!(await add.isEnabled().catch(() => false))) continue;
    await add.click();
    await shopper.getByText(/Added to your cart/).waitFor();
    if (++bought === 2) break;
  }
  await go(shopper, "/juniper/cart");
  await look(shopper, "cart");
  await go(shopper, "/juniper/checkout");
  await look(shopper, "checkout");
  await button(shopper, "Place order").click();
  await shopper.getByText(/Thank you for your order/).waitFor();
  await look(shopper, "thank_you");
  await go(shopper, "/juniper/orders");
  await look(shopper, "orders");
  await shopper.getByRole("link", { name: /JUNIPER-/ }).first().click();
  await shopper.getByRole("heading", { level: 1, name: /JUNIPER-/ }).waitFor();
  await look(shopper, "order");
  await go(shopper, "/juniper/account");
  await look(shopper, "account");
  await go(shopper, "/juniper/messages");
  await look(shopper, "messages");
  await go(shopper, "/juniper/support");
  await look(shopper, "support_empty");
  await button(shopper, "Start a conversation").first().click();
  await shopper.getByText("What can we help you investigate today?").waitFor();
  await look(shopper, "support_new");
  for (const text of ["Where is my order?", "I want to speak to a human"]) {
    await shopper.getByLabel("Your message").fill(text);
    await button(shopper, "Send message").click();
    await shopper.locator(".support-messages").getByText(text, { exact: true }).last().waitFor();
    await shopper.waitForLoadState("networkidle");
    await shopper.waitForTimeout(400);
  }
  await look(shopper, "support");

  for (const name of ["ana", "maria"]) {
    const staff = await visitor();
    await go(staff, "/juniper/staff/support");
    if (name === "ana") await look(staff, "staff_sign_in");
    await staff.getByLabel("Staff email").fill(`${name}@example.com`);
    await staff.getByLabel("Password").fill(password);
    await button(staff, "Sign in to staff desk").click();
    await button(staff, "Open refunds").waitFor();
    await staff.waitForLoadState("networkidle");
    if (name === "ana") {
      await button(staff, "Claim case").click();
      await staff.getByText(/You answer this chat/).waitFor();
      await staff.waitForLoadState("networkidle");
      await look(staff, "staff_case");
    } else {
      await button(staff, "Open refunds").click();
      await button(staff, "Open control room").click();
      await staff.waitForLoadState("networkidle");
      await look(staff, "staff_manager");
    }
  }
  await guestTour;
  check("no page errors", errors);
} catch (error) {
  check("the tour finished", [error.stack]);
} finally {
  await browser?.close();
  site?.httpServer.close();
  api.stdin.write("quit\n");
  await new Promise((done) => api.once("exit", done));
}
await writeFile(resolve(evidence, "page_tour.json"), JSON.stringify(results, null, 2) + "\n");
console.log(`${results.filter((item) => item.ok).length} of ${results.length} passed`);
process.exit(results.every((item) => item.ok) ? 0 : 1);
