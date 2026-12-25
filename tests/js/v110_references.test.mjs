// V1.1 (E, D2): the reference times of Ohne Speed on the circuits page, leaderboard, "Your Best" and the Stint
// Analyzer (best laps only against the hotlap, a stint only against the race pace), and the page "What's new".
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><main id="app"></main></body>`, { url: "http://localhost/dashboard", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage, Event: dom.window.Event });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.HTMLCanvasElement.prototype.getContext = () => null;
const settle = (ms = 60) => new Promise((r) => setTimeout(r, ms));
const text = (n) => n.textContent.replace(/\s+/g, " ");
const app = document.getElementById("app");

const SOURCE = { name: "Ohne Speed", url: "https://docs.google.com/x/pubhtml" };
const steps = (base) => ["Alien", "Competitive", "Good", "Good", "Midpack", "Midpack", "Tail-ender", "Offline"]
  .map((level, i) => ({ percent: 100 + i, level, lap_time: Math.round(base * (100 + i)) / 100 }));
const ref = (car_class, hotlap, extra = {}) => ({ car_class, track_label: "x", hotlap, calculated: false, patch: "1.4+", as_of: "2026-12-22",
  fetched_at: "2026-12-24T12:00:00", race_pace: steps(hotlap ?? 100), ...extra });
const REFERENCES = {
  Monza: [ref("Hypercar", 94.22), ref("GTE", null, { calculated: true, patch: null })],
  Imola: [ref("LMP2 ELMS", 90.0, { patch: "1.5+" })],
  "Bahrain International Circuit": [ref("Hypercar", 104.65)],
};
const pr = (track_name, car_class, lap_time) => ({ track_name, car_class, lap_time, car_name: "#1", car_model: "car", set_at: "2026-12-01T10:00:00", class_best_time: lap_time });
const PRS = [pr("Monza", "Hypercar", 95.956), pr("Imola", "LMP2 ELMS", 91.571), pr("Bahrain International Circuit", "Hypercar", 107.343),
  pr("Monza", "GT3", 108.0), pr("Monza", "GTE", 108.5), pr("Spa", "Hypercar", 130.0)];
const own = (cls, lap_time) => ({ id: 7, car_class: cls, lap_time });
const calls = [];
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://x");
  const p = decodeURIComponent(u.pathname);
  calls.push(p + u.search);
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), headers: { get: () => null }, json: async () => body, text: async () => JSON.stringify(body) });
  const track = u.searchParams.get("track_name");
  if (p === "/api/v1/public/reference-times") return json({ track_name: track, source: SOURCE, references: REFERENCES[track] || [] });
  if (p === "/api/v1/public/reference-times/tracks") return json({ source: SOURCE, tracks: u.searchParams.getAll("track_name").map((name) => ({ track_name: name, references: REFERENCES[name] || [] })) });
  if (p === "/api/v1/public/drivers/1") return json({ driver_id: 1, display_name: "Mika", total_laps: 6, tracks_driven: 4, cars_driven: 1, teams: [], recent_activity: [], personal_records: PRS });
  if (p === "/api/v1/circuits/cards") return json({ tracks: { Monza: { outline: null, error: "none", status: 404, my_best: null, my_class_bests: { Hypercar: own("Hypercar", 95.956), GTE: own("GTE", 108.5) } } } });
  if (p === "/api/v1/public/circuits") return json({ classes: ["Hypercar", "GTE", "GT3"], venues: [{ venue: "Monza", lap_count: 3, layouts: [{ track_name: "Monza", lap_count: 3, driver_count: 1,
    records: ["Hypercar", "GTE", "GT3"].map((c, i) => ({ car_class: c, lap_id: 90 + i, lap_time: 95 + i, driver_id: 2, driver_name: "Other", car_model: "car" })) }] }] });
  if (p === "/api/v1/dashboard/sessions") return json({ total: 0, offset: 0, sessions: [] });
  if (p === "/api/v1/teams/mine") return json([]);
  return json({ detail: `unexpected ${p}` }, 404);
};
const refCalls = () => calls.filter((c) => c.startsWith("/api/v1/public/reference-times")).length;

const { store } = await import("../../web/js/core/state.js");
const { setLanguage, initLanguage } = await import("../../web/js/core/i18n.js");
const R = await import("../../web/js/core/references.js");
const { clearApiCache } = await import("../../web/js/core/api.js");
store.setSession({ driverId: 1, displayName: "Mika", authToken: "t" });
const { renderDashboard } = await import("../../web/js/pages/dashboard.js");
const { renderCircuits } = await import("../../web/js/pages/circuits.js");
const { showReference } = await import("../../web/js/pages/leaderboard.js");
const { showPaceReference } = await import("../../web/js/stints/section_summary.js");
const { renderWhatsNew } = await import("../../web/js/pages/whats_new.js");
const { WHATS_NEW } = await import("../../web/js/core/whats_new_data.js");

// ------------------------------------------------------------------ the figures
assert.equal(R.hotlapPercent(95.956, ref("Hypercar", 94.22)), 101.8);
assert.equal(R.hotlapPercent(91.571, ref("LMP2 ELMS", 90.0)), 101.7);
assert.equal(R.hotlapPercent(107.343, ref("Hypercar", 104.65)), 102.6);
assert.equal(R.hotlapPercent(100, ref("GTE", null, { calculated: true })), null);
assert.equal(R.hotlapPercent(100, ref("GTE", 99, { calculated: true })), null);
assert.equal(R.hotlapPercent(100, undefined), null);
const pace = ref("Hypercar", 100);   // 100 Alien, 101 Competitive, 102-103 Good, 104-105 Midpack, 106 Tail-ender, 107 Offline
for (const [median, level, next, seconds] of [[99, "Alien", null, null], [100, "Alien", null, null], [101, "Competitive", "Alien", 1],
  [101.9, "Good", "Competitive", 0.9], [103, "Good", "Competitive", 2], [104, "Midpack", "Good", 1], [106, "Tail-ender", "Midpack", 1], [120, "Offline", "Tail-ender", 14]]) {
  const got = R.paceLevel(median, pace);
  assert.equal(got.level, level, String(median));
  assert.equal(got.next, next);
  if (seconds !== null) assert.ok(Math.abs(got.seconds - seconds) < 1e-6, `${median}: ${got.seconds}`);
}

for (const [lang, expected] of [["en", { p: ["101.8%", "101.7%", "102.6%"], level: "Good, 0.9 s to Competitive", calc: "Calculated only, no driven hotlap", own: "Your best 1:35.956 = 101.8%", asof: "as of 22/12/2026", news: "What's new" }],
  ["de", { p: ["101,8 %", "101,7 %", "102,6 %"], level: "Good, 0,9 s bis Competitive", calc: "Nur berechnet, keine gefahrene Hotlap", own: "Deine Beste 1:35.956 = 101,8 %", asof: "Stand 22.12.2026", news: "Was ist neu" }]]) {
  setLanguage(lang);
  await initLanguage();
  clearApiCache();

  // ---------------------------------------------------------------- Your Best
  app.innerHTML = "";
  const before = refCalls();
  await renderDashboard(app);
  await settle();
  assert.equal(refCalls() - before, 1, "one request for all tracks of the dashboard");
  const table = app.querySelector(".best-table");
  for (const p of expected.p) assert.ok(text(table).includes(p), `${lang} ${p}: ${text(table)}`);
  const cells = [...table.querySelectorAll("tbody tr:not(.best-table__group)")].map(text);
  const gt3 = cells.find((c) => c.includes("GT3"));
  assert.ok(!gt3.includes("%") && !gt3.toLowerCase().includes("patch"), `no reference, nothing shown: ${gt3}`);
  const gte = cells.find((c) => c.includes("GTE"));
  assert.ok(gte.includes(expected.calc) && !gte.includes("%"), gte);
  const spa = cells.find((c) => c.includes("2:10.000"));
  assert.ok(!spa.includes("%"), spa);
  const notes = text(app);
  assert.ok(notes.includes("Ohne Speed") && notes.includes(expected.asof) && /patch 1\.4\+/i.test(notes) && /patch 1\.5\+/i.test(notes), notes);
  assert.equal(app.querySelector(".ref-source a").href, SOURCE.url);

  // ---------------------------------------------------------------- circuits
  app.innerHTML = "";
  await renderCircuits(app);
  await settle();
  const block = app.querySelector(".circuit__reference");
  assert.ok(block, "a reference table on the card");
  assert.ok(text(block).includes("1:34.22") && text(block).includes(expected.p[0]) && text(block).includes("Ohne Speed") && text(block).includes(expected.asof), text(block));
  assert.equal(block.querySelectorAll("tbody tr").length, 2, "GT3 has none");
  assert.ok(text(block.querySelector('tr[data-class="GTE"]')).includes(expected.calc));
  assert.ok(!text(block.querySelector('tr[data-class="GTE"]')).includes("%"));
  assert.ok(!block.querySelector(".circuit__own-record, .tag--valid, .sector--best"), "a reference is never dressed as a record");

  // ---------------------------------------------------------------- leaderboard
  const slot = document.createElement("div");
  await showReference(slot, "Monza", "Hypercar");
  assert.ok(text(slot).includes("1:34.22") && text(slot).includes(expected.own) && /patch 1\.4\+/i.test(text(slot)) && text(slot).includes("Ohne Speed"), text(slot));
  const calculated = document.createElement("div");
  await showReference(calculated, "Monza", "GTE");
  assert.ok(text(calculated).includes(expected.calc) && !text(calculated).includes("%"), text(calculated));
  const none = document.createElement("div");
  await showReference(none, "Monza", "GT3");
  await showReference(none, "Spa", "Hypercar");
  assert.equal(none.childNodes.length, 0);

  // ---------------------------------------------------------------- stint: the median against the race pace only
  const stint = document.createElement("div");
  await showPaceReference(stint, { track_name: "Monza", car_class: "Hypercar" }, { median: 94.22 * 1.019 });
  assert.ok(text(stint).includes(expected.level), text(stint));
  assert.ok(text(stint).includes("Ohne Speed") && /patch 1\.4\+/i.test(text(stint)) && text(stint).includes(expected.asof));
  const empty = document.createElement("div");
  await showPaceReference(empty, { track_name: "Monza", car_class: "GT3" }, { median: 100 });
  await showPaceReference(empty, { track_name: "Monza", car_class: "Hypercar" }, { median: null });
  assert.equal(empty.childNodes.length, 0);

  // ---------------------------------------------------------------- what's new
  app.innerHTML = "";
  await renderWhatsNew(app);
  assert.equal(app.querySelector("h1").textContent, expected.news);
  assert.deepEqual([...app.querySelectorAll("li")].map((li) => li.textContent), WHATS_NEW.flatMap((r) => r.points[lang]));
}
assert.ok(refCalls() > 0);
for (const release of WHATS_NEW) {
  assert.ok(release.points.en.length <= 5, release.version);
  assert.equal(release.points.de.length, release.points.en.length, release.version);
}
assert.equal(WHATS_NEW[0].version, "1.1.0");

console.log("V110_REFERENCES-OK");
process.exit(0);
