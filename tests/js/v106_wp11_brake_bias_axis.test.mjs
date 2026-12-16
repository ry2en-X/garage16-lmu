// V1.0.6 WP-11 (A4) — the brake-bias hint names the right direction per axle:
//   a front wheel that locks repeatedly -> bias to the rear; a rear wheel -> bias to the front.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/analysis", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
dom.window.GARAGE16_API_BASE_URL = "";

const { cornerHints } = await import("../../web/js/analysis/coaching.js");
const vals = { brake: 1000, min: 95, throttle: 1400, exit: 156, res: {} };
const corner = { n: 1, start: 900, end: 1500, apex: 1100, delta: 0.2, a: vals, b: vals };
const hint = (wheel) => cornerHints(corner, [{ at: 1050, wheel, peak: -40 }], { laps: 5, wheels: { [wheel]: 3 } })
  .find((h) => h.kind === "lockup_setup").text;

for (const wheel of ["fl", "fr"]) {
  assert.match(hint(wheel), /move the brake bias to the rear\./, wheel);
  assert.ok(!/to the front/.test(hint(wheel)), wheel);
}
for (const wheel of ["rl", "rr"]) {
  assert.match(hint(wheel), /move the brake bias to the front\./, wheel);
  assert.ok(!/to the rear/.test(hint(wheel)), wheel);
}
console.log("V106_WP11_BRAKE_BIAS_AXIS-OK");
