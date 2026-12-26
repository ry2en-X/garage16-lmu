// V1.1.2 — deciding on a waiting lap inside the analysis: only with the admin area open in this tab, only for a waiting
// lap; the decision goes out with the reason and the next waiting lap opens. A strange session start harms nobody.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><main id="app"></main></body>`, { url: "http://localhost/analysis/5", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.scrollTo = () => {};
const lap = (id, status, extra = {}) => ({ id, review_status: status, driver_name: "Mika", lap_time: 90.1, is_valid: true, track_name: "Monza", validation: { findings: [], ...extra } });
const further = lap(7, "pending", { review: { decision: "further" } });
const back = { lap: lap(5, "held"), queue: [lap(5, "held"), further, lap(9, "held")] };
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  const path = new URL(url, "http://x").pathname;
  calls.push([init.method || "GET", path, init.body]);
  const body = path.endsWith("/admin/laps/5") ? back.lap : path.endsWith("/admin/review") ? back.queue : { status: "ok" };
  return { ok: true, status: 200, statusText: "200", json: async () => body };
};
const { adminStore } = await import("../../web/js/core/admin_store.js");
const { reviewBar, reviewNote } = await import("../../web/js/analysis/review_bar.js");

assert.equal(await reviewBar(5), null);
assert.equal(calls.length, 0, "without the admin area nothing is asked");

adminStore.setToken("x");
const bar = await reviewBar(5);
document.getElementById("app").appendChild(bar);
assert.match(bar.textContent, /1 more waiting/, "a lap marked for further review does not come up again");
bar.querySelector("input").value = "off track";
bar.querySelector('[data-decision="further"]').click();
await new Promise((r) => setTimeout(r, 30));
const [method, path, body] = calls.at(-1)[1].includes("/review") ? calls.at(-1) : calls.find((c) => c[0] === "POST");
assert.equal(method, "POST");
assert.match(path, /admin\/laps\/5\/review$/);
assert.deepEqual(JSON.parse(body), { decision: "further", note: "off track" });
assert.equal(dom.window.location.pathname, "/analysis/9");

back.lap = lap(5, "cleared");
assert.equal(await reviewBar(5), null, "decided already");
assert.equal(reviewNote({}), null);
assert.match(reviewNote({ review_note: "<b>x</b>" }).textContent, /<b>x<\/b>/);
console.log("V112_REVIEW_BAR-OK");
