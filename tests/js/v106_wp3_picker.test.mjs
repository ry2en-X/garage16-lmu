// V1.0.6 WP-3 — the LapTime Analyzer's lap picker ("Choose Lap 1 / Lap 2", tab "My laps"):
//   * "Load older" pages on by offset; laps are never listed twice; groups that are open stay open
//   * the track / car filters come from /laps/facets (all laps, however old) and are sent to the server
//   * a double click loads one block; a filter change drops the answer of the old filter
//   * "All loaded" at the end; with a track fixed (Lap 2) the list pages by offset too
//   * the facets of an older server missing: the list works without filters
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/analysis", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true }));
dom.window.localStorage.setItem("garage16_language", "en");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : "");
const { renderLapPicker, PICKER_PAGE } = await import("../../web/js/pages/analysis_picker.js");
assert.equal(PICKER_PAGE, 100);

const lap = (id, over = {}) => ({ id, track_name: "Monza", car_name: "499P #7", car_model: "499P", lap_number: id, lap_time: 100 + id / 100, is_valid: true,
  uploaded_at: "2026-12-01T10:00:00", data_level: "full", ...over });
const range = (from, to, over) => Array.from({ length: to - from + 1 }, (_, i) => lap(to - i, over));   // newest (highest id) first
const FACETS = [
  { track_name: "Monza", car_model: "499P", session_type: 10, laps: 150 },
  { track_name: "Fuji Speedway", car_model: "Oreca 07", session_type: 1, laps: 3 },
];
const calls = [];
let myLaps = (u) => [];
let facets = () => ({ facets: FACETS });
let gate = null;
globalThis.fetch = async (url) => {
  calls.push(url);
  const u = new URL(url, "http://x");
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => body, text: async () => JSON.stringify(body) });
  if (u.pathname === "/api/v1/laps/facets") { const f = facets(); return f instanceof Error ? json({ detail: "no" }, 404) : json(f); }
  if (u.pathname === "/api/v1/laps") { const wait = gate; const body = myLaps(u); if (wait) await wait; return json(body); }
  if (/^\/api\/v1\/drivers\/\d+\/laps$/.test(u.pathname)) return json(myLaps(u));
  if (u.pathname.includes("/catalog/")) return json([]);
  if (u.pathname.includes("/leaderboard")) return json([]);
  return json({}, 200);
};
const root = document.getElementById("root");
const lapCalls = () => calls.filter((c) => /\/api\/v1\/laps\?|\/api\/v1\/laps$/.test(c));
const ids = () => [...root.querySelectorAll(".picker__row")].map((r) => Number(r.querySelector("td:nth-child(2)").textContent.replace("#", "")));

async function mount(context = {}) {
  calls.length = 0;
  root.innerHTML = "";
  renderLapPicker(root, { title: "Choose Lap 1", context, onPick: () => {} });
  await sleep(30);
}

// ---- Lap 1: all tracks. 101 rows come back (limit+1) -> there is more
myLaps = (u) => {
  const offset = Number(u.searchParams.get("offset") || 0);
  if (u.searchParams.get("track_name") === "Fuji Speedway") return [lap(3, { track_name: "Fuji Speedway", car_model: "Oreca 07" }), lap(2, { track_name: "Fuji Speedway", car_model: "Oreca 07" })];
  // 150 laps, newest first: ids 150 … 1; the page asks for 101 rows
  const all = range(1, 150);
  return all.slice(offset, offset + Number(u.searchParams.get("limit")));
};
await mount();
assert.match(lapCalls()[0], /limit=101/);
assert.ok(!/offset=/.test(lapCalls()[0]));
assert.ok(calls.some((c) => c.includes("/api/v1/laps/facets")), "the filters come from one small request, at the same time");
assert.equal(ids().length, 100);
assert.equal(text(root.querySelector(".picker__more .subtitle")), "100 laps loaded");
const group = root.querySelector("details.picker__group");
assert.ok(group.open, "the first track is open");
group.open = true;
assert.equal(text(root.querySelector('[data-more="laps"]')), "Load older");

// ---- Load older: a double click = one request; the open group stays open; no lap twice
calls.length = 0;
const more = root.querySelector('[data-more="laps"]');
more.click();
more.click();
await sleep(30);
assert.equal(lapCalls().length, 1);
assert.match(lapCalls()[0], /offset=100/);
assert.equal(ids().length, 150);
assert.equal(new Set(ids()).size, 150, "no lap twice");
assert.equal(root.querySelectorAll("details.picker__group").length, 1, "same track: still one group");
assert.ok(root.querySelector("details.picker__group").open);
assert.equal(root.querySelector('[data-more="laps"]'), null);
assert.equal(text(root.querySelector("[data-all-loaded]")), "All loaded");
assert.equal(text(root.querySelector(".picker__group-meta")), "150 laps · best 1:40.010");

// ---- the filter offers a track that is in no loaded lap, and goes to the server
const trackSelect = root.querySelector('[data-filter="track"]');
assert.ok([...trackSelect.options].some((o) => o.value === "Fuji Speedway"));
calls.length = 0;
trackSelect.value = "Fuji Speedway";
trackSelect.dispatchEvent(new dom.window.Event("change"));
await sleep(30);
assert.match(lapCalls()[0], /track_name=Fuji\+Speedway/);
assert.match(lapCalls()[0], /exact=true/, "an exact track name, not a search");
assert.deepEqual(ids().sort(), [2, 3]);
const carSelect = root.querySelector('[data-filter="car"]');
carSelect.value = "Oreca 07";
carSelect.dispatchEvent(new dom.window.Event("change"));
await sleep(30);
assert.match(lapCalls().at(-1), /car_model=Oreca\+07/);

// ---- a filter change while a block is on its way: the old answer is dropped
await mount();
let release;
gate = new Promise((r) => { release = r; });
root.querySelector('[data-more="laps"]').click();            // slow: offset 100
await sleep(5);
gate = null;
const ts = root.querySelector('[data-filter="track"]');
ts.value = "Fuji Speedway";
ts.dispatchEvent(new dom.window.Event("change"));
await sleep(30);
assert.deepEqual(ids().sort(), [2, 3]);
release();
await sleep(30);
assert.deepEqual(ids().sort(), [2, 3], "the late answer of the old filter is not shown");

// ---- an older server without /laps/facets: the list, no filters
facets = () => new Error("404");
await mount();
assert.equal(root.querySelector(".lap-filters"), null);
assert.equal(ids().length, 100);

// ---- Lap 2 (a track is fixed): pages by offset with has_more; only the car filter
facets = () => ({ facets: FACETS });
dom.window.localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true }));
myLaps = (u) => {
  const offset = Number(u.searchParams.get("offset") || 0);
  const all = range(1, 130);
  return { driver_id: 1, driver_name: "Me", laps: all.slice(offset, offset + 100), has_more: offset + 100 < 130 };
};
await mount({ track: "Monza", carModel: "499P" });
[...root.querySelectorAll(".picker__tabs button")].find((b) => b.textContent === "My laps").click();
await sleep(30);
assert.equal(ids().length, 100);
assert.equal(root.querySelector('[data-filter="track"]'), null, "the track is fixed: no track filter");
assert.ok(root.querySelector('[data-filter="car"]'));
assert.equal(text(root.querySelector('[data-more="laps"]')), "Load more laps");
root.querySelector('[data-more="laps"]').click();
await sleep(30);
assert.equal(ids().length, 130);
assert.ok(calls.some((c) => /\/drivers\/1\/laps\?.*offset=100/.test(c)));
assert.equal(text(root.querySelector("[data-all-loaded]")), "All loaded");

// ---- nothing at all
myLaps = () => [];
facets = () => ({ facets: [] });
await mount();
assert.match(text(root), /No laps found here/);
console.log("V106_WP3_PICKER-OK");
