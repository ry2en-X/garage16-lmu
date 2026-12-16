// V1.0.6 WP-3 — the Stint Analyzer's session list: compact rows, the kind badge, filters, "Load older".
//   * practice / qualifying / race badge; a session type that is none of them gets no badge
//   * page one asks for the facets; the filters are sent to the server (session_kind, track_name, car_model)
//     and offer a track that is not in the first block
//   * "Load older" sends before_id = next_before_id, appends, never lists a session twice, ends with "All loaded"
//   * a double click loads one block; a filter change while a request runs drops the old answer
//   * an old server (no has_more): the list as before, no button, no filters
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/stints", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true }));
dom.window.localStorage.setItem("garage16_language", "en");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : "");

const F = await import("../../web/js/core/lap_filters.js");

// ---------------------------------------------------------------- the kinds
assert.deepEqual([0, 1, 4, 5, 8, 10, 13].map(F.sessionKind), ["practice", "practice", "practice", "qualifying", "qualifying", "race", "race"]);
for (const unknown of [9, 14, 99, -1, null, undefined, "10", 10.5, NaN]) assert.equal(F.sessionKind(unknown), null, `type ${String(unknown)} is none of the three`);
assert.equal(F.kindBadge(9), null, "the warm-up gets no badge");
assert.equal(F.kindBadge(undefined), null);
assert.equal(text(F.kindBadge(10)), "Race");
assert.ok(F.kindBadge(10).classList.contains("kind-badge--race"));
assert.equal(text(F.kindBadge(6)), "Qualifying");
assert.equal(text(F.kindBadge(2)), "Practice");

// ---------------------------------------------------------------- facets narrow each other
const FACETS = [
  { track_name: "Fuji Speedway", car_model: "Oreca 07", session_type: 1, laps: 10 },
  { track_name: "Monza", car_model: "499P", session_type: 10, laps: 30 },
  { track_name: "Monza", car_model: "499P", session_type: 5, laps: 6 },
  { track_name: "Monza", car_model: "Oreca 07", session_type: 10, laps: 6 },
  { track_name: "Bahrain", car_model: "499P", session_type: 9, laps: 4 },
];
{
  const all = F.facetChoices(FACETS, {});
  assert.deepEqual(all.cars, ["499P", "Oreca 07"]);
  assert.equal(all.tracks.length, 3);
  assert.deepEqual(all.kinds, ["practice", "qualifying", "race"], "type 9 is not a kind");
  assert.deepEqual(F.facetChoices(FACETS, { track: "Fuji Speedway" }).cars, ["Oreca 07"]);
  assert.deepEqual(F.facetChoices(FACETS, { car: "499P" }).tracks.sort(), ["Bahrain", "Monza"]);
  assert.deepEqual(F.facetChoices(FACETS, { track: "Monza", car: "499P" }).kinds, ["qualifying", "race"]);
  assert.deepEqual(F.facetChoices(null, {}), { tracks: [], cars: [], kinds: [] });
}

// ---------------------------------------------------------------- a server with 3 blocks
const mk = (id, over = {}) => ({
  key_lap_id: id, track_name: "Monza", car_model: "499P", session_type: 10, started: 1700000000 - id * 1000, ended: 1700000500 - id * 1000,
  laps: [{ id: id - 1 }, { id }], consistency: { best: 100.5, median: 101.2 }, trend: null, ...over,
});
const BLOCKS = {
  "": { sessions: [mk(60, { session_type: 1 }), mk(50, { session_type: 6 }), mk(40, { session_type: 9 })], has_more: true, next_before_id: 39 },
  "39": { sessions: [mk(30), mk(40), mk(20, { session_type: 10 })], has_more: true, next_before_id: 19 },   // 40 comes again: must not be listed twice
  "19": { sessions: [mk(10, { track_name: "Fuji Speedway", car_model: "Oreca 07" })], has_more: false, next_before_id: null },
};
const head = { driver_id: 1, own: true, total: 3, drivers: [{ id: 1, name: "Me", own: true }] };
const calls = [];
let gate = null;          // when set: a promise the next answer waits for
let respond = (u) => ({ ...head, ...BLOCKS[u.searchParams.get("before_id") || ""] });
globalThis.fetch = async (url) => {
  calls.push(url);
  const u = new URL(url, "http://x");
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => body, text: async () => JSON.stringify(body) });
  if (u.pathname === "/api/v1/stints/sessions") {
    const wait = gate;
    const body = respond(u);
    if (wait) await wait;
    return json(body);
  }
  return json({}, 200);
};

const { renderStints } = await import("../../web/js/pages/stints.js");
const root = document.getElementById("root");
const rows = () => [...root.querySelectorAll(".slist__row")].map((r) => r.getAttribute("data-key"));
const sessionCalls = () => calls.filter((c) => c.includes("/stints/sessions"));
async function draw() {
  calls.length = 0;
  root.innerHTML = "";
  await renderStints(root);
  await sleep(10);
}
const withFacets = (body) => ({ ...body, facets: FACETS });

// ---- page one
respond = (u) => {
  const before = u.searchParams.get("before_id") || "";
  if (u.searchParams.get("session_kind") === "qualifying") return { ...head, sessions: [mk(50, { session_type: 6 })], has_more: false, next_before_id: null };
  if (u.searchParams.get("track_name") === "Fuji Speedway") return { ...head, sessions: [BLOCKS["19"].sessions[0]], has_more: false, next_before_id: null };
  const body = { ...head, ...BLOCKS[before] };
  return before ? body : withFacets(body);
};
await draw();
assert.match(sessionCalls()[0], /limit=20/);
assert.match(sessionCalls()[0], /facets=true/, "page one asks for what was driven");
assert.deepEqual(rows(), ["60", "50", "40"]);
assert.equal(root.querySelectorAll(".session__summary").length, 3, "compact rows, no big cards");
assert.equal(root.querySelectorAll(".sess").length, 0);
assert.ok(root.querySelector('a[href="/stints/lap/50"]'), "a row opens the session by its key lap");
const badges = [...root.querySelectorAll(".slist__row")].map((r) => (r.querySelector(".kind-badge") ? r.querySelector(".kind-badge").textContent : null));
assert.deepEqual(badges, ["Practice", "Qualifying", null], "type 9: no badge rather than a wrong one");
assert.ok(root.querySelector('.slist__row[data-key="60"]') && !root.querySelector('.slist__row[data-key="60"]').classList.contains("slist__row--race"));
assert.ok(root.querySelector(".lap-filters"), "the filters are there");
assert.equal(text(root.querySelector('[data-more="older"]')), "Load older");

// ---- Load older: a double click loads ONE block
let release;
gate = new Promise((r) => { release = r; });
calls.length = 0;
const button = root.querySelector('[data-more="older"]');
button.click();
button.click();
await sleep(5);
root.querySelector('[data-more="older"]').click();
release();
gate = null;
await sleep(30);
assert.equal(sessionCalls().length, 1, "one request for three clicks");
assert.match(sessionCalls()[0], /before_id=39/);
assert.deepEqual(rows(), ["60", "50", "40", "30", "20"], "40 came again and is shown once");
assert.ok(root.querySelector('.slist__row[data-key="20"]').classList.contains("slist__row--race"), "a race stands out");
assert.equal(text(root.querySelector(".slist__footer .subtitle")), "5 sessions loaded");
// ---- the last block
root.querySelector('[data-more="older"]').click();
await sleep(30);
assert.deepEqual(rows(), ["60", "50", "40", "30", "20", "10"]);
assert.equal(root.querySelector('[data-more="older"]'), null, "nothing older: no button");
assert.equal(text(root.querySelector("[data-all-loaded]")), "All loaded");

// ---- a filter goes to the server and reaches a track that is not in the first block
calls.length = 0;
const trackSelect = root.querySelector('[data-filter="track"]');
assert.ok([...trackSelect.options].some((o) => o.value === "Fuji Speedway"), "a track of the oldest block is offered");
trackSelect.value = "Fuji Speedway";
trackSelect.dispatchEvent(new dom.window.Event("change"));
await sleep(30);
assert.match(sessionCalls()[0], /track_name=Fuji\+Speedway/);
assert.ok(!/before_id/.test(sessionCalls()[0]), "a new filter starts at the newest block");
assert.deepEqual(rows(), ["10"]);
const carSelect = root.querySelector('[data-filter="car"]');
assert.deepEqual([...carSelect.options].map((o) => o.value), ["", "Oreca 07"], "the cars of that track only");
// back to all, then a kind
trackSelect.value = "";
trackSelect.dispatchEvent(new dom.window.Event("change"));
await sleep(30);
assert.deepEqual(rows(), ["60", "50", "40"]);
calls.length = 0;
const kindSelect = root.querySelector('[data-filter="kind"]');
kindSelect.value = "qualifying";
kindSelect.dispatchEvent(new dom.window.Event("change"));
await sleep(30);
assert.match(sessionCalls()[0], /session_kind=qualifying/);
assert.deepEqual(rows(), ["50"]);
assert.equal(text(root.querySelector("[data-all-loaded]")), "All loaded");

// ---- a filter change while a request runs: the old answer is dropped
await draw();
let releaseOld;
gate = new Promise((r) => { releaseOld = r; });
root.querySelector('[data-more="older"]').click();                 // the slow request for block 2
await sleep(5);
gate = null;
const kind2 = root.querySelector('[data-filter="kind"]');
kind2.value = "qualifying";
kind2.dispatchEvent(new dom.window.Event("change"));                // fast request for the new filter
await sleep(30);
assert.deepEqual(rows(), ["50"]);
releaseOld();                                                       // the old answer arrives late
await sleep(30);
assert.deepEqual(rows(), ["50"], "the late answer of the old filter is not shown");

// ---- an error of a block: a message, the list stays, a second try works
await draw();
respond = (u) => { throw new Error("boom"); };
root.querySelector('[data-more="older"]').click();
await sleep(30);
assert.deepEqual(rows(), ["60", "50", "40"]);
assert.ok(root.querySelector(".slist__status .notice--error"), "the error is shown");
assert.ok(root.querySelector('[data-more="older"]'), "and the button is still there");

// ---- an old server: no has_more -> as before
respond = () => ({ ...head, total: 25, sessions: [mk(60), mk(50)] });
await draw();
assert.deepEqual(rows(), ["60", "50"]);
assert.equal(root.querySelector('[data-more="older"]'), null);
assert.equal(root.querySelector(".lap-filters"), null, "no facets, no filters");
assert.match(text(root.querySelector(".slist__footer")), /Showing your 2 most recent sessions of 25/);

// ---- nothing yet / nothing for a filter
respond = () => ({ ...head, total: 0, sessions: [], has_more: false });
await draw();
assert.match(text(root), /No laps uploaded yet/);

// ---- the badge in the head of an opened session
{
  const lap = (i) => ({ id: 500 + i, lap_number: i, lap_time: 100 + i * 0.01, is_valid: true, sector_times: [33, 33, 34], flags: [], clean: true, stint: 1, tyre_set: 1, tyre_age: i,
    pit: { lane_s: 0, stationary_s: 0, starts_in_pits: false, ends_in_pits: false }, pitstops: 0 });
  const laps = [1, 2, 3, 4, 5].map(lap);
  const session = (type) => ({ laps, stints: [{ number: 1, reasons: ["session_start"], lap_ids: laps.map((l) => l.id), first_lap: 1, last_lap: 5, laps: 5, clean_laps: 5, compound: "Medium", tyre_set: 1, duration_s: 500 }],
    pit_stops: [], tyre_sets: [], reference_lap_time: 100, summary: { laps: 5, clean_laps: 5, valid_laps: 5, best: 100.01, median_clean: 100.03, has_pit_data: true, has_context: true, has_traffic: true },
    driver: { id: 1, name: "Me", own: true }, partial: false, track_name: "Monza", car_model: "499P", session_type: type, started: 1700000000, ended: 1700000500 });
  for (const [type, expected] of [[10, "Race"], [5, "Qualifying"], [2, "Practice"], [9, null], [null, null]]) {
    globalThis.fetch = async (url) => {
      const u = new URL(url, "http://x");
      const body = u.pathname === "/api/v1/stints/session" ? session(type) : {};
      return { ok: true, status: 200, statusText: "200", json: async () => body, text: async () => JSON.stringify(body) };
    };
    dom.window.history.pushState({}, "", "/stints?lap=501");
    root.innerHTML = "";
    await renderStints(root);
    for (let i = 0; i < 40 && !root.querySelector(".stint-head"); i += 1) await sleep(10);
    const badge = root.querySelector(".stint-head .kind-badge");
    assert.equal(badge ? badge.textContent : null, expected, `session type ${type} in the head`);
  }
}
console.log("V106_WP3_AELTERE-OK");
