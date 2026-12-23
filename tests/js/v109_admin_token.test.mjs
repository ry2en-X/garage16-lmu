// V1.0.9 A5: the admin area says that the admin token is too short (and goes on working), in both languages; a proper
// token shows nothing, a server before 1.0.9 (404) neither; too many wrong tokens are explained. jsdom + mocked API.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const lang = process.argv[2] || "both";
const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/admin", pretendToBeVisual: true });
for (const k of ["window", "document", "localStorage", "sessionStorage", "history", "location"]) globalThis[k] = dom.window[k];
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
if (lang === "both") {
  // the language is read once: the German half runs in a process of its own
  const { spawnSync } = await import("node:child_process");
  const { fileURLToPath } = await import("node:url");
  const german = spawnSync(process.execPath, [fileURLToPath(import.meta.url), "de"], { encoding: "utf8" });
  assert.equal(german.status, 0, german.stdout + german.stderr);
}
dom.window.localStorage.setItem("garage16_language", lang === "de" ? "de" : "en");

let access = { status: 200, body: { token_problem: "short", min_length: 32 } };
let reports = 200;
const json = (body, status = 200) => ({ ok: status < 400, status, statusText: "x", json: async () => body, text: async () => JSON.stringify(body) });
globalThis.fetch = async (url) => {
  const path = new URL(url, "http://localhost").pathname;
  if (path === "/api/v1/admin/access") return json(access.body, access.status);
  if (path === "/api/v1/admin/reports") return reports === 200 ? json([]) : json({ detail: "Too many wrong admin tokens from this address. Try again later." }, reports);
  return json({ detail: "Not Found" }, 404);
};
const { initLanguage } = await import("../../web/js/core/i18n.js");
await initLanguage();
const { renderAdmin } = await import("../../web/js/pages/admin.js");
const words = lang === "de"
  ? { short: "Dein Admin-Token ist zu kurz.", length: "mindestens 32 Zeichen", many: "Zu viele falsche Admin-Token" }
  : { short: "Your admin token is too short.", length: "at least 32 characters", many: "Too many wrong admin tokens from your address" };

async function open() {
  dom.window.sessionStorage.setItem("lmu_garage_admin_token", "tok");
  const page = document.createElement("div");
  document.body.appendChild(page);
  await renderAdmin(page);
  return page;
}

let page = await open();
let warning = page.querySelector("[data-token-warning]");
assert.ok(warning, "a short token is reported");
assert.ok(warning.textContent.includes(words.short) && warning.textContent.includes(words.length), warning.textContent);
assert.ok(warning.querySelector("code").textContent.includes("secrets.token_urlsafe(32)"));
assert.ok(warning.classList.contains("notice--error") && !warning.getAttribute("style"), "the theme's own colours, light and dark");
assert.ok(page.querySelector('[data-tab="Drivers"]'), "and the admin area works all the same");

access = { status: 200, body: { token_problem: null, min_length: 32 } };
assert.equal((await open()).querySelector("[data-token-warning]"), null, "a proper token");
access = { status: 404, body: { detail: "Not Found" } };
page = await open();
assert.equal(page.querySelector("[data-token-warning]"), null, "a server before 1.0.9");
assert.ok(page.querySelector('[data-tab="Drivers"]'));

reports = 429;
page = await open();
assert.ok(page.textContent.includes(words.many), page.textContent);
assert.ok(page.querySelector("#adminToken"), "the token can be entered again");

console.log("V109_ADMIN_TOKEN-OK");
