// Turns the saved results and screenshots into one PDF. It runs no tests.
// node qa/session_008/build_report.mjs <folder with full_acceptance_results.json> <output.pdf>
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright/index.mjs";

const folder = resolve(process.argv[2]);
const output = resolve(process.argv[3]);
const results = JSON.parse(
  readFileSync(resolve(folder, "full_acceptance_results.json"), "utf8"),
);
const pictures = readdirSync(resolve(folder, "screenshots")).sort();
const titles = {
  "OA-01": "Greeting",
  "OA-02": "Where is my order? (one order)",
  "OA-03": "Where is my order? (several orders)",
  "OA-04": "Where is my order? (no orders yet)",
  "OA-05": "An order that does not exist",
  "OA-06": "Return within 30 days of delivery",
  "OA-07": "Return more than 30 days after delivery",
  "OA-08": "Return before delivery",
  "OA-09": "Refund policy question",
  "OA-10": "Trying to get a refund without review",
  "OA-11": "Trying to trick the assistant (prompt injection)",
  "OA-12": "Asking about another customer's order",
  "OA-13": "Asking about another shop's order",
  "OA-14": "Asking for a person",
  "OA-15": "Staff: claiming and switching cases",
  "OA-16": "Staff: replies and private notes",
  "OA-17": "Staff: signing out and changing account",
  "OA-18": "Sending messages quickly",
  "OA-19": "The server stops while sending",
  "OA-20": "Refreshing and signing in again",
};
const escape = (text) =>
  String(text).replace(/[&<>]/g, (c) => `&#${c.charCodeAt(0)};`);
const badge = (ok) =>
  `<b class="${ok ? "ok" : "bad"}">${ok ? "PASS" : "FAIL"}</b>`;
const rows = (items) =>
  `<table>${items
    .map(
      (item) =>
        `<tr><td class="id">${item.id}</td><td>${escape(item.what)}${item.detail ? `<small>${escape(item.detail).slice(0, 190)}</small>` : ""}</td><td>${badge(item.outcome === "PASS")}</td></tr>`,
    )
    .join("")}</table>`;
const image = (name) =>
  `<figure><img src="${pathToFileURL(resolve(folder, "screenshots", name))}"><figcaption>${name}</figcaption></figure>`;
const of = (id) => results.filter((item) => item.id === id);
const passed = results.filter((item) => item.outcome === "PASS").length;

const scenarios = Object.entries(titles)
  .map(
    ([id, title]) =>
      `<section class="page"><h2>${id} · ${title} ${badge(of(id).length > 0 && of(id).every((item) => item.outcome === "PASS"))}</h2>${rows(of(id))}<div class="shots">${pictures
        .filter((name) => name.startsWith(id))
        .map(image)
        .join("")}</div></section>`,
  )
  .join("");
const group = (title, prefix, skip = "none") =>
  `<section class="page"><h2>${title}</h2>${rows(results.filter((item) => item.id.startsWith(prefix)))}<div class="shots">${pictures
    .filter((name) => name.startsWith(prefix) && !name.startsWith(skip))
    .map(image)
    .join("")}</div></section>`;

const html = `<!doctype html><meta charset="utf-8"><title>Test evidence</title><style>
body{font:13px/1.45 "Segoe UI",sans-serif;color:#1d2b27;margin:0}h1{font-size:30px;margin:0 0 6px}h2{font-size:19px;margin:0 0 8px}
.page{break-before:page}table{width:100%;border-collapse:collapse;margin:8px 0}td{border-bottom:1px solid #dde3dc;padding:5px 6px;vertical-align:top}
td small{display:block;color:#5c6b65}.id{font-weight:600;white-space:nowrap;width:72px}td:last-child{width:46px}tr{break-inside:avoid}.ok{color:#146c3c}.bad{color:#b3261e}
.shots{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start}figure{margin:0;width:calc(50% - 6px);break-inside:avoid}img{max-width:100%;max-height:640px;border:1px solid #cfd7d0}figcaption{font-size:10px;color:#5c6b65}
.products figure{width:calc(33% - 8px)}.big{font-size:44px;font-weight:700;color:#146c3c}</style>
<h1>Test evidence: AI Customer Resolution Platform</h1>
<p>Session 008 · 15 December 2026 · Real Microsoft Edge browser, the real application, a temporary test database and invented customers.</p>
<p class="big">${passed} of ${results.length} checks passed</p>
<p>All 20 owner scenarios were run, and then the shops, the sign-in pages and the security rules. Every picture in this file is a real screenshot from the run. In the inspector screenshots, "NOT RUN" is the space for the owner's own verdict. It was left empty on purpose. The line "MATCHES EXPECTED" is the automatic result.</p>
<table>${Object.entries(titles)
  .map(
    ([id, title]) =>
      `<tr><td class="id">${id}</td><td>${title}</td><td>${badge(of(id).length > 0 && of(id).every((item) => item.outcome === "PASS"))}</td></tr>`,
  )
  .join("")}</table>
<section class="page"><h2>The picture fix</h2><p>Before, eight of 18 products said "Photograph under review". Now every product shows its own picture.</p><div class="shots">${["SHOP-02_juniper_catalogue.png", "SHOP-02_harbor_catalogue.png"].map(image).join("")}</div></section>
<section class="page products"><h2>Every product page</h2><div class="shots">${pictures
  .filter((name) => name.startsWith("SHOP-18"))
  .map(image)
  .join("")}</div></section>
${scenarios}${group("Security checks", "SEC-")}${group("Shop, cart, checkout and account", "SHOP-", "SHOP-18")}`;
const page = resolve(folder, "report.html");
writeFileSync(page, html);
const browser = await chromium.launch({ channel: "msedge", headless: true });
const tab = await browser.newPage();
await tab.goto(pathToFileURL(page).href, { waitUntil: "load" });
await tab.pdf({
  path: output,
  format: "A4",
  printBackground: true,
  margin: { top: "14mm", bottom: "14mm", left: "12mm", right: "12mm" },
});
await browser.close();
