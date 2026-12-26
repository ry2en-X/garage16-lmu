// V1.2: the switch for Garage16's own track rules says what it would change and changes nothing before the click.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="a"></div></body>`, { url: "http://localhost/admin" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

let state = { enabled: true, laps: 1 };
let fail = false;
const puts = [];
globalThis.fetch = async (url, options = {}) => {
  const path = new URL(url, "http://x").pathname;
  const json = (body) => ({ ok: true, status: 200, json: async () => body });
  if (path.endsWith("/review/own-rules")) {
    if (fail) return { ok: false, status: 503, json: async () => ({ detail: "busy" }) };
    const { enabled } = JSON.parse(options.body);
    puts.push(enabled);
    state = { enabled, laps: 120 };
    return json({ ...state, changed: 120 });
  }
  return json({ groups: [], laps: 0, auto_release: { enabled: false, days: 7, default_days: 7 }, auto_released: [], data_hints: [], own_rules: state });
};
const tick = () => new Promise((r) => setTimeout(r, 10));
const { renderReviewGroups } = await import("../../web/js/pages/admin_review.js");
const wrap = await renderReviewGroups("tok");
document.getElementById("a").appendChild(wrap);
const card = () => wrap.querySelector("[data-own-rules-card]");
const button = () => card().querySelector("[data-own-rules]");
assert.equal(card().dataset.ownRulesCard, "on");
assert.ok(card().textContent.includes("1 lap would count in addition."), card().textContent);
assert.equal(puts.length, 0);
fail = true;
button().click();
await tick();
assert.ok(card().querySelector(".notice--error") && !button().disabled, "an error is shown and the button works again");
fail = false;
button().click();
await tick();
assert.deepEqual(puts, [false]);
assert.equal(card().dataset.ownRulesCard, "off");
assert.ok(wrap.querySelector("[data-own-rules-done]").textContent.includes("120"));
button().click();
await tick();
assert.deepEqual(puts, [false, true]);
console.log("V120_OWN_RULES-OK");
