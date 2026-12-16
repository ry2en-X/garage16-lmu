// V1.0.5 — the Stint Analyzer page (B1, F5/E5, E3, F7, A4 of the V1.0.5 analysis), in jsdom.
//   * the head: five figures and only statements the data carries; the section bar
//   * sections without a statement are folded (not removed) — and in practice/qualifying the
//     race-only ones (pit stops, forecast, strategy); a click opens them and the choice survives a
//     filter change
//   * team mates: "join a team" only without a team; in a team without a team mate on this
//     combination the other text, folded
//   * the first column of the stint tables stays in place when the table scrolls sideways (CSS)
//   * the page loads with ONE request when the server includes rule sets, sessions and team
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import fs from "node:fs";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/stints?lap=510", pretendToBeVisual: true });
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
const { Event } = dom.window;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : "");

// ---------------------------------------------------------------- a session
function lapsOf(n, { perLap = 0.05, warm = true } = {}) {
  return Array.from({ length: n }, (_, k) => {
    const i = k + 1;
    const jitter = (Math.sin(i * 7.31) * 0.08);
    return {
      id: 500 + i, lap_number: i, lap_time: 100 + perLap * i + jitter + (warm && i <= 2 ? 1.2 - 0.5 * i : 0), is_valid: true,
      sector_times: [33, 33, 34], condition: "dry", stint: 1, tyre_set: 1, tyre_age: i,
      pit: { lane_s: 0, stationary_s: 0, starts_in_pits: false, ends_in_pits: false }, pitstops: 0, place: null, compound: "Medium",
      fuel_start_l: 80 - 2 * k, fuel_end_l: 78 - 2 * k, fuel_used_l: 2.1, fuel_added_l: null, fuel_sector_l: null, fuel_capacity_l: 90,
      energy_used_pct: null, energy_end_pct: null, engine_map: null, tyres_changed: null, wear_left_pct: null, wear_left_avg: null, wear_used_avg: null,
      tyre_temp_c: null, tyre_temp_avg: null, tyre_pressure_avg: null, brake_max_c: null, traffic_ahead_share: 0, traffic_behind_share: 0,
      blue_flag_share: 0, places_gained: 0, places_lost: 0, damage: null, session_left_s: null, max_laps: null, flags: [], clean: true,
    };
  });
}
function sessionOf(laps, { type = 1, combinationBest = 99.8, extra = {} } = {}) {
  const best = Math.min(...laps.map((l) => l.lap_time));
  return {
    laps,
    stints: [{ number: 1, reasons: ["session_start"], lap_ids: laps.map((l) => l.id), first_lap: 1, last_lap: laps.length, laps: laps.length, clean_laps: laps.length,
      compound: "Medium", tyre_set: 1, wear_left_start: null, wear_left_end: null, fuel_start_l: 80, fuel_end_l: 60, duration_s: 1000 }],
    pit_stops: [], tyre_sets: [{ number: 1, compound: "Medium", stints: [1], wear_left_start: null, laps: laps.length, new_at_start: null, wear_left_end: null }],
    reference_lap_time: 100.3,
    summary: { laps: laps.length, clean_laps: laps.length, valid_laps: laps.length, best, combination_best: combinationBest, median_clean: 100.3,
      fuel_per_lap_l: 2.1, energy_per_lap_pct: null, fuel_capacity_l: 90, fuel_end_l: 60, energy_end_pct: null, session_left_s: null, max_laps: null,
      has_pit_data: true, has_context: true, has_traffic: true },
    driver: { id: 1, name: "Me", own: true }, partial: false, track_name: "Monza", car_model: "Ferrari 499P", session_type: type,
    started: 1700000000, ended: 1700001000, ...extra,
  };
}
const INCLUDED = {
  rule_sets: [{ id: 9, name: "Sprint 1h", track_name: "Monza", rules: { race_minutes: 60 } }],
  compare: { driver_id: 1, own: true, total: 1, drivers: [{ id: 1, name: "Me", own: true }, { id: 2, name: "Mate", own: false }],
    sessions: [{ key_lap_id: 520, started: 1700000000, laps: [{ id: 501 }, { id: 520 }], consistency: { best: 100.1 } },
      { key_lap_id: 420, started: 1690000000, laps: [{ id: 401 }, { id: 420 }], consistency: { best: 100.4 } }] },
  team: { track_name: "Monza", car_model: "Ferrari 499P", valid_laps_only: true, in_team: true, drivers: [
    { driver_id: 1, name: "Me", own: true, consistency: { laps: 20, clean_laps: 20, best: 100.1, median: 100.5, stdev: 0.1, within_half_second: 15 }, fuel_per_lap_l: 2.1, energy_per_lap_pct: null, wear_per_lap_pct: null }] },
};

let SESSION = sessionOf(lapsOf(20), { extra: INCLUDED });
let DRIVERS = INCLUDED.team;
const calls = [];
globalThis.fetch = async (url) => {
  calls.push(url);
  const u = new URL(url, "http://x");
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => body, text: async () => JSON.stringify(body) });
  if (u.pathname === "/api/v1/stints/session") return json(SESSION);
  if (u.pathname === "/api/v1/stints/sessions") return json(INCLUDED.compare);
  if (u.pathname === "/api/v1/stints/drivers") return json(DRIVERS);
  if (u.pathname === "/api/v1/stints/rule-sets") return json({ rule_sets: INCLUDED.rule_sets });
  return json({ detail: "unexpected " + u.pathname }, 500);
};

const { renderStints, isOpen, isRace } = await import("../../web/js/pages/stints.js");
const { sessionSummary } = await import("../../web/js/stints/section_summary.js");
const S = await import("../../web/js/stints/stats.js");
const root = document.getElementById("root");
async function open(session) {
  SESSION = session;
  calls.length = 0;
  root.innerHTML = "";
  await renderStints(root);
  for (let i = 0; i < 40 && !root.querySelector("#stint-pace"); i += 1) await sleep(10);
  await sleep(20);
}
const folded = (id) => root.querySelector(`#${id}`).classList.contains("stint-card--folded");

// ================================================================ the head (B1)
{
  const laps = lapsOf(20);
  const all = new Set(laps.map((l) => l.id));
  const sum = sessionSummary(sessionOf(laps), all);
  assert.deepEqual(sum.figures.map((x) => x.key), ["best", "median", "consistency", "change", "fuel"]);
  assert.match(sum.figures.find((x) => x.key === "fuel").value, /2\.10 L/);
  assert.ok(sum.statements.length >= 2 && sum.statements.length <= 3, sum.statements.join(" | "));
  assert.match(sum.statements[0], /s off your best on this track with this car \(1:39\.800\)/);
  assert.match(sum.statements.join(" "), /Consistency ± 0\.\d\d\d s over 20 clean laps/);
  // a session without trend, without a combination best and with scattered laps: no invented statement
  const flat = lapsOf(6, { perLap: 0, warm: false });
  const flatSum = sessionSummary(sessionOf(flat, { combinationBest: null }), new Set(flat.map((l) => l.id)));
  assert.equal(flatSum.statements.filter((x) => /faster than the first 5|slower than the first 5|per lap of tyre age/.test(x)).length, 0);
  assert.ok(["n.s.", "—"].includes(flatSum.figures.find((x) => x.key === "change").value.textContent), "no trend: n.s. or a dash, never a number");
  // warm-up: the last 5 clearly faster than the first 5
  const warm = lapsOf(12, { perLap: -0.12, warm: false });
  const warmSum = sessionSummary(sessionOf(warm, { combinationBest: null }), new Set(warm.map((l) => l.id)));
  assert.match(warmSum.statements.join(" "), /Last 5 clean laps 0\.\d\d s faster than the first 5 – warm-up phase or less fuel/);
}

// ================================================================ practice: the page
await open(sessionOf(lapsOf(20), { type: 1, extra: INCLUDED }));
// (the track names of the whole site — /public/catalog/venues — are not the page's own data)
const stintCalls = () => calls.filter((c) => c.includes("/stints/"));
assert.deepEqual(stintCalls().length, 1, `one request for the whole page: ${stintCalls().join(", ")}`);
assert.match(stintCalls()[0], /include=rule_sets%2Ccompare%2Cteam/);
const summary = root.querySelector("#stint-summary");
assert.ok(summary, "the head");
assert.ok(root.querySelector("#stint-summary").compareDocumentPosition(root.querySelector(".stint-filters")) & dom.window.Node.DOCUMENT_POSITION_FOLLOWING, "the head is above the filters");
assert.equal(summary.querySelectorAll(".sess__stat").length, 5);
const nav = root.querySelector(".stint-nav");
assert.deepEqual([...nav.querySelectorAll("a")].map((a) => a.textContent), ["Overview", "Pace", "Tyres", "Fuel", "Strategy", "Compare", "Laps"]);
assert.equal(nav.querySelector("a").getAttribute("href"), "#stint-summary");
// practice (type 1): pit stops, forecast, strategy folded — not removed
assert.equal(isRace(1), false);
assert.equal(isRace(10), true);
for (const id of ["stint-pits", "stint-forecast", "stint-strategy"]) {
  assert.ok(root.querySelector(`#${id}`), `${id} is still there`);
  assert.ok(folded(id), `${id} folded in practice`);
  assert.equal(root.querySelector(`#${id} .stint-card__body`).hidden, true);
}
assert.ok(folded("stint-traffic"), "no traffic lap: folded");
assert.match(text(root.querySelector("#stint-traffic .stint-card__title")), /Traffic · no traffic/);
assert.match(text(root.querySelector("#stint-pits .stint-card__title")), /no pit stop/);
assert.ok(!folded("stint-pace") && !folded("stint-fuel"));
// the strategy calculator uses the included rule sets (no request)
assert.equal(root.querySelector("#stint-strategy select").options.length, 2);
// a click opens a folded section, a filter change keeps it open
const toggle = root.querySelector("#stint-strategy .stint-card__toggle");
assert.equal(toggle.getAttribute("aria-expanded"), "false");
toggle.click();
assert.ok(!folded("stint-strategy"));
const trafficBox = [...root.querySelectorAll(".stint-filter")].find((l) => /traffic/.test(l.textContent)).querySelector("input");
trafficBox.checked = false;
trafficBox.dispatchEvent(new Event("change"));
assert.ok(!folded("stint-strategy"), "the user's choice survives a re-render");
assert.ok(folded("stint-forecast"));
// the section bar opens a folded section
const strategyLink = [...root.querySelectorAll(".stint-nav a")].find((a) => a.textContent === "Strategy");
assert.equal(strategyLink.getAttribute("href"), "#stint-pits");
strategyLink.click();
assert.ok(!folded("stint-pits"), "the bar opened the pit stops");
assert.equal(stintCalls().length, 1, "filters and folding load nothing");
// E3: in a team, but no team mate on this combination
const team = root.querySelector("#stint-drivers");
assert.match(text(team), /No team mate has driven this track with this car yet\./);
assert.doesNotMatch(text(team), /Join a team/);
assert.ok(folded("stint-drivers"), "only you in the table: folded");
// the session comparison: drivers and sessions from the included list
await sleep(10);
const cmp = root.querySelector("#stint-sessions");
const [selDriver, selSession] = cmp.querySelectorAll("select");
assert.deepEqual([...selDriver.options].map((o) => o.textContent), ["Me (you)", "Mate"]);
assert.equal(selSession.options.length, 2, "this session left out, the other one offered");

// ================================================================ race: open
await open(sessionOf(lapsOf(20), { type: 10, extra: INCLUDED }));
assert.ok(!folded("stint-strategy"), "race: the strategy calculator is open");
assert.ok(folded("stint-pits"), "but a race without a pit stop has nothing to say there");
assert.equal(isOpen(root.querySelector("#stint-pace"), SESSION, { open: {} }), true);

// ================================================================ E3 without a team; an old server (no include)
DRIVERS = { ...INCLUDED.team, in_team: false };
await open(sessionOf(lapsOf(20), { type: 10 }));
assert.ok(stintCalls().length >= 3, "an old server: the extra requests as before");
for (let i = 0; i < 20 && !/Join a team/.test(text(root.querySelector("#stint-drivers"))); i += 1) await sleep(10);
assert.match(text(root.querySelector("#stint-drivers")), /Join a team to compare yourself with your team mates here\./);
assert.ok(folded("stint-drivers"));
// with a team mate on the combination: open, no hint
DRIVERS = { ...INCLUDED.team, drivers: [...INCLUDED.team.drivers, { driver_id: 2, name: "Mate", own: false, consistency: { laps: 6, clean_laps: 6, best: 100.0, median: 100.2, stdev: 0.08, within_half_second: 6 } }] };
await open(sessionOf(lapsOf(20), { type: 10 }));
for (let i = 0; i < 20 && !/Mate/.test(text(root.querySelector("#stint-drivers"))); i += 1) await sleep(10);
assert.match(text(root.querySelector("#stint-drivers")), /Mate/);
assert.doesNotMatch(text(root.querySelector("#stint-drivers")), /Join a team|No team mate/);
assert.ok(!folded("stint-drivers"));

// ================================================================ F7: the first column stays in place
const css = fs.readFileSync(new URL("../../web/css/styles.css", import.meta.url), "utf8");
assert.match(css, /\.stint-table th:first-child, \.stint-table td:first-child \{ position: sticky; left: 0;/);
assert.match(css, /\.stint-nav \{ position: sticky; top: 0;/);

console.log("V105_STINTS_PAGE-OK");
