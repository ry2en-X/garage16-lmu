// V1.1 (A3) — "not scored: left the track" instead of "in review", the figure on the driver page, and the admin's
// button: preview first, then exactly the previewed laps.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="a"></div><div id="b"></div></body>`, { url: "http://localhost/admin" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const calls = [];
let preview = {
  waiting: 5, count: 2, counting_now: 1, lap_ids: [7, 8],
  laps: [{ id: 7, driver_name: "Ann", track_name: "Ring", car_model: "Car A", lap_time: 94, best_time: 90, review_status: "held" },
    { id: 8, driver_name: "Bob", track_name: "Ring", car_model: "Car A", lap_time: 95, best_time: 90, review_status: "pending" }],
};
let profile = { driver_id: 1, display_name: "Me", total_laps: 12, tracks_driven: 2, cars_driven: 1, personal_records: [], recent_activity: [], teams: [], progress: null,
  laps_all: 24, laps_valid: 19, laps_accepted: 11, laps_invalid: 6, laps_review: 3, laps_not_scored: 4 };
globalThis.fetch = async (url, options = {}) => {
  const p = new URL(url, "http://x").pathname;
  calls.push([options.method || "GET", p, options.body ? JSON.parse(options.body) : null]);
  const json = (body) => ({ ok: true, status: 200, json: async () => body });
  if (p.endsWith("/admin/review/cleanup")) return json(options.method === "POST" ? { status: "ok", done: [7, 8], skipped: 0 } : preview);
  if (p.endsWith("/admin/review/groups")) return json({ groups: [], laps: 0, auto_release: { enabled: false, days: 7, default_days: 7 }, auto_released: [], data_hints: [] });
  if (p.endsWith("/public/drivers/1")) return json(profile);
  if (p.endsWith("/catalog/venues")) return json([]);
  return json({ combos: [], selected: null, days: [] });
};
const tick = () => new Promise((r) => setTimeout(r, 10));
const posts = () => calls.filter(([method]) => method !== "GET");

const { renderReviewGroups } = await import("../../web/js/pages/admin_review.js");
let refreshed = 0;
const wrap = await renderReviewGroups("tok", () => { refreshed += 1; });
document.getElementById("a").appendChild(wrap);
assert.ok(!calls.some(([, p]) => p.endsWith("/cleanup")), "opening the page asks for nothing");
wrap.querySelector('[data-cleanup="preview"]').click();
await tick();
assert.equal(posts().length, 0, "the preview changes nothing");
assert.deepEqual([...wrap.querySelectorAll("[data-cleanup-lap]")].map((n) => n.dataset.cleanupLap), ["7", "8"]);
assert.ok(wrap.textContent.includes("2 of 5 waiting laps") && wrap.textContent.includes("1 of them counts provisionally"));
assert.ok(!wrap.textContent.includes("null"));
wrap.querySelector('[data-cleanup="apply"]').click();
await tick();
assert.deepEqual(posts().map(([method, , body]) => [method, body]), [["POST", { lap_ids: [7, 8] }]]);
assert.ok(wrap.querySelector("[data-cleanup-done]").textContent.includes("2 laps are no longer in the queue."));
assert.equal(refreshed, 1, "the list of single laps follows");
preview = { waiting: 3, count: 0, counting_now: 0, lap_ids: [], laps: [] };
wrap.querySelector('[data-cleanup="preview"]').click();
await tick();
assert.ok(wrap.textContent.includes("No waiting lap fits this rule.") && !wrap.querySelector('[data-cleanup="apply"]'));

const { renderDriverProfile, lapFigures } = await import("../../web/js/pages/driver.js");
const b = document.getElementById("b");
await renderDriverProfile(b, 1);
const figures = lapFigures(profile).map(([key, value]) => [key, value]);
assert.deepEqual(figures, [["uploaded", 24], ["valid", 11], ["invalid", 6], ["review", 3], ["not_scored", 4]]);
assert.equal(figures.slice(1).reduce((sum, [, n]) => sum + n, 0), 24);
assert.ok(b.textContent.includes("you left the track, and the lap was no best"));
assert.equal(lapFigures({ ...profile, laps_not_scored: 0 }).length, 4, "nothing to say: the figures of before");

const { validityText } = await import("../../web/js/analysis/health.js");
assert.equal(validityText({ is_valid: true, review_status: "not_scored" }), "Not scored: left the track");
console.log("V110_NOT_SCORED-OK");
