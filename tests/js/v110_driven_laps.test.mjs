// V1.1 — "Driven laps" (own driver page, dashboard card) and the reference lap control of the LapTime Analyzer.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/driver/me" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const row = (car_class, track_name, car_model, valid, invalid, in_review, not_scored) => ({ car_class, track_name, car_model, valid, invalid, in_review, not_scored });
const rows = [
  row("GT3", "Imola", "BMW M4", 2, 0, 0, 0),
  row("Hypercar", "Imola", "Porsche 963", 5, 1, 1, 0),
  row("Hypercar", "Fuji Speedway", "Porsche 963", 8, 2, 0, 1),
  row(null, "Imola", "Old car", 1, 0, 0, 0),
];
let reference = null;
const calls = [];
globalThis.fetch = async (url, options = {}) => {
  const u = new URL(url, "http://x");
  const method = options.method || "GET";
  const json = (body, status = 200) => ({ ok: status < 400, status, headers: { get: () => null }, json: async () => body });
  if (u.pathname.endsWith("/drivers/me/lap-counts")) return json({ rows });
  if (u.pathname.endsWith("/reference-laps")) {
    calls.push([method, u.search, options.body]);
    if (method === "PUT") {
      reference = { lap_id: JSON.parse(options.body).lap_id, lap_time: 91.2, own: false, driver_name: "Fast", state: "ok" };
      return json(reference);
    }
    if (method === "DELETE") { reference = null; return json({}, 204); }
    return json({ reference_laps: reference ? [reference] : [] });
  }
  return json([]);
};
const tick = () => new Promise((r) => setTimeout(r, 20));

const { store } = await import("../../web/js/core/state.js");
store.getSession = () => ({ driverId: 7, displayName: "Me", authToken: "x" });
const { addUp, lapCountsCard, lapCountsSection, lapsHref } = await import("../../web/js/pages/lap_counts.js");

const other = lapCountsSection(8);
const section = lapCountsSection(7);
await tick();
assert.equal(other.children.length, 0, "nothing on another driver's page");
assert.deepEqual(addUp(rows), { total: 21, valid: 16, invalid: 3, in_review: 1, not_scored: 1 });

const num = (node, key) => node.querySelector(`[data-figure="${key}"] .lap-counts__n`)?.textContent;
const classes = [...section.querySelectorAll("details.lap-counts__group")];
assert.deepEqual(classes.map((c) => c.dataset.class), ["Hypercar", "GT3", ""], "most laps first");
assert.equal(classes[0].dataset.color, "hypercar");
const head = classes[0].querySelector("summary");
assert.equal(head.querySelector('[data-figure="total"]').textContent, "18");
assert.deepEqual(["valid", "invalid", "in_review", "not_scored"].map((k) => num(head, k)), ["13", "3", "1", "1"]);
assert.deepEqual([...classes[0].querySelectorAll("[data-track]")].map((n) => n.dataset.track), ["Fuji Speedway", "Imola"]);
assert.equal(classes[0].querySelector("a.lap-counts__track").getAttribute("href"), "/analysis?track=Fuji+Speedway&validity=all");
assert.equal(lapsHref("Imola", "invalid"), "/analysis?track=Imola&validity=invalid");
const sum = section.querySelector(".lap-counts__line--sum");
assert.equal(sum.querySelector('[data-figure="total"]').textContent, "21");
assert.ok(section.querySelector(".help-note__text").textContent.includes("before V1.1 may be missing"));

section.querySelector('button[data-mode="track"]').click();
const tracks = [...section.querySelectorAll("details.lap-counts__group")];
assert.deepEqual(tracks.map((n) => [n.dataset.track, n.querySelector('summary [data-figure="total"]').textContent]), [["Fuji Speedway", "11"], ["Imola", "10"]]);
assert.ok(tracks[1].textContent.includes("BMW M4") && tracks[1].textContent.includes("Old car"));

const card = lapCountsCard();
await tick();
assert.ok(card.textContent.includes("21 laps"));
assert.ok(card.querySelector("a").getAttribute("href").endsWith("?section=laps"));

// --- the reference lap
const { referenceControl } = await import("../../web/js/core/reference_lap.js");
const lapA = { id: 1, track_name: "Imola", car_model: "Porsche 963" };
const lapB = { id: 2, track_name: "Imola", car_model: "Porsche 963" };
let compared = null;
const control = referenceControl({ lapA, lapB: { ...lapB, car_model: "BMW M4" }, onCompare: (id) => { compared = id; } });
await tick();
assert.ok(control.querySelector('[data-ref="set-a"]') && !control.querySelector('[data-ref="set-b"]'), "Lap 2 of another car is no reference");
assert.ok(!control.querySelector('[data-ref="remove"]'));
control.querySelector('[data-ref="set-a"]').click();
await tick();
assert.deepEqual(JSON.parse(calls.at(-1)[2]), { lap_id: 1, track_name: "Imola", car_model: "Porsche 963" });
assert.ok(control.textContent.includes("(Lap 1)") && !control.querySelector('[data-ref="compare"]'));
control.querySelector('[data-ref="remove"]').click();
await tick();
assert.equal(calls.at(-1)[0], "DELETE");

reference = { lap_id: 9, lap_time: 90, own: true, state: "invalid" };
const again = referenceControl({ lapA, lapB, onCompare: (id) => { compared = id; } });
await tick();
assert.ok(again.querySelector('[data-ref-state="invalid"]'));
again.querySelector('[data-ref="compare"]').click();
await tick();
assert.equal(compared, 9);

reference = { lap_id: null, state: "deleted" };
const gone = referenceControl({ lapA, onCompare: () => {} });
await tick();
assert.ok(gone.textContent.includes("was deleted") && !gone.querySelector('[data-ref="compare"]') && gone.querySelector('[data-ref="remove"]'));
assert.ok(!gone.querySelector(".notice--error"));
console.log("V110_DRIVEN_LAPS-OK");
