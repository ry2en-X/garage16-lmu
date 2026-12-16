// V1.0.6 WP-11 (A13) — the time in the Stint Analyzer's session list follows the language of the page, not the browser's.
process.env.TZ = "UTC";
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/stints", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "de");

const { timeOf } = await import("../../web/js/stints/session_list.js");
const afternoon = Date.UTC(2025, 11, 6, 13, 5) / 1000;
// the default locale of this process is an English one; the page is German
assert.equal(timeOf(afternoon), "13:05", "German page: 24 hours, no AM/PM");
assert.equal(timeOf(Date.UTC(2025, 11, 6, 10, 48) / 1000), "10:48");
assert.equal(timeOf(NaN), "");
assert.equal(timeOf(undefined), "");
console.log("V106_WP11_TIME_LOCALE-OK");
