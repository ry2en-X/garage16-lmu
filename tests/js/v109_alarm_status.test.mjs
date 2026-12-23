// V1.0.9 — Admin, Operations: one line about the server's Discord alarm (off / on / open faults / not delivered).
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/admin", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

let alerts;
const uploads = { total: 0, counts: { accepted: 0, duplicate: 0, rejected: 0, error: 0 }, failure_rate: null, client_versions: [], reasons: [],
  recent_failures: [], timeline: [], duration_ms: { p50: null, p95: null, max: null } };
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://x");
  const body = u.pathname === "/api/v1/admin/operations" ? { server_version: "1", analysis_cache_version: 1, insights_version: 1, uploads, alerts } : { detail: "x" };
  const status = u.pathname === "/api/v1/admin/operations" ? 200 : 500;
  return { ok: status === 200, status, statusText: "", json: async () => body, text: async () => JSON.stringify(body) };
};
const { renderOperationsTab } = await import("../../web/js/pages/admin.js");

async function shown(state) {
  alerts = state;
  const tab = await renderOperationsTab("tok");
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
  return { text: tab.textContent.replace(/\s+/g, " "), tag: [...tab.querySelectorAll(".card-row")].find((r) => /Discord alarm/.test(r.textContent))?.lastChild.className };
}

assert.match((await shown({ state: "off", last_error: null, open: [] })).text, /Discord alarm\s*off/);
let r = await shown({ state: "on", last_error: null, open: [] });
assert.match(r.text, /on, nothing open/);
assert.match(r.tag, /tag--valid/);
r = await shown({ state: "on", last_error: null, open: [{ key: "storage", text: "Speicher fast voll: nur noch 1,5 GB frei.", told: true }] });
assert.match(r.text, /on, open: 1/);
assert.match(r.text, /Speicher fast voll/);
assert.match(r.tag, /tag--invalid/);
r = await shown({ state: "on", last_error: "HTTP 404", open: [] });
assert.match(r.text, /messages are not delivered \(HTTP 404\)/, "a deleted webhook is seen here, it cannot report itself");
assert.match((await shown({ state: "invalid", last_error: null, open: [] })).text, /address not valid/);
assert.equal((await shown(undefined)).tag, undefined, "an older server sends nothing about it");
console.log("V109_ALARM_STATUS-OK");
