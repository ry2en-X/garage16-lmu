// V1.1 A2: the admin area names .env settings that still hold a placeholder; none = no notice. jsdom + mocked API.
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

let access = { status: 200, body: { token_problem: null, min_length: 32, placeholder_settings: ["GARAGE16_DISCORD_INVITE_URL"] } };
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
async function open() {
  dom.window.sessionStorage.setItem("lmu_garage_admin_token", "tok");
  const page = document.createElement("div");
  document.body.appendChild(page);
  await renderAdmin(page);
  return page;
}

const notice = (await open()).querySelector("[data-placeholder-warning]");
assert.ok(notice, "the placeholder is reported");
assert.ok(notice.textContent.includes(lang === "de" ? "Platzhalter in der .env." : "Placeholder in the .env."), notice.textContent);
assert.ok(notice.textContent.includes("GARAGE16_DISCORD_INVITE_URL"));
access = { status: 200, body: { token_problem: null, min_length: 32, placeholder_settings: [] } };
assert.equal((await open()).querySelector("[data-placeholder-warning]"), null);

console.log("V110_PLACEHOLDER_WARNING-OK");
