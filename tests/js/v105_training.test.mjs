// V1.0.5 WP-G — set-up diary note, goals and the training history page, in jsdom.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><main id="app"></main></body>`, { url: "http://localhost/training/imola/oreca-07", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
dom.window.GARAGE16_API_BASE_URL = "";
localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true }));
localStorage.setItem("garage16_lang", "en");

const calls = [];
globalThis.fetch = async (url, init = {}) => {
  const u = new URL(url, "http://localhost");
  calls.push({ method: init.method || "GET", path: u.pathname, body: init.body ? JSON.parse(init.body) : null });
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: "x", json: async () => body });
  if (u.pathname === "/api/v1/stints/session-note" && init.method === "PUT") {
    const b = JSON.parse(init.body);
    return json({ own: true, note: { setup_name: b.setup_name, text: b.text } });
  }
  if (u.pathname === "/api/v1/stints/session-note" && init.method === "DELETE") return { ok: true, status: 204, json: async () => null };
  if (u.pathname === "/api/v1/stints/session-note") return json({ own: true, note: { setup_name: "Loaded", text: null } });
  if (u.pathname === "/api/v1/goals" && init.method === "PUT") {
    const b = JSON.parse(init.body);
    return json({ track_name: b.track_name, car_model: b.car_model, target_time: b.target_time, sector_times: null, best: 92.4, gap: 0.9, reached: false, progress_pct: 10, sectors: null, ideal: null, ideal_gap: null });
  }
  if (u.pathname === "/api/v1/goals") return json({ goals: [{ track_name: "Imola", car_model: "Oreca 07", target_time: 91.5, best: 92.4, gap: 0.9, reached: false, progress_pct: 40 }] });
  return json({ detail: `unexpected ${u.pathname}` }, 404);
};
const settle = (ms = 30) => new Promise((r) => setTimeout(r, ms));

const { link } = await import("../../web/js/core/link.js");
const { matchRoute } = await import("../../web/js/core/routes.js");
const { parseLapTime, formatGap, goalBox, goalsCard } = await import("../../web/js/core/goal.js");
const { sessionNoteBox, noteSummary } = await import("../../web/js/core/session_note.js");
const { chartSeries, drawHistory, sessionTypeLabel } = await import("../../web/js/pages/training.js");

// ---------------------------------------------------------------- links and routes
assert.equal(link.training({ track: "Imola (Enzo e Dino Ferrari)", car: "Oreca 07" }), "/training/imola-enzo-e-dino-ferrari/oreca-07");
assert.equal(link.training({ track: "Fuji Speedway" }), "/training/fuji-speedway");
assert.equal(link.training({ track: "Fuji Speedway", car: "Porsche 963", driver: 4 }), "/training/fuji-speedway/porsche-963?driver=4");
assert.equal(matchRoute("/training/fuji-speedway/porsche-963").route.name, "training");
assert.deepEqual(matchRoute("/training/fuji-speedway").params, { track: "fuji-speedway" });
assert.equal(matchRoute("/training/a/b/c"), null);

// ---------------------------------------------------------------- lap time input
assert.equal(parseLapTime("1:31.600"), 91.6);
assert.equal(parseLapTime("1:31,6"), 91.6);
assert.equal(parseLapTime("91.6"), 91.6);
assert.equal(parseLapTime(" 3:27.000 "), 207);
for (const bad of ["", "abc", "1:75.0", "0", "1:2:3", "-5"]) assert.equal(parseLapTime(bad), null, bad);
assert.equal(formatGap(0.6), "+0.600 s");
assert.equal(formatGap(-1.2), "−1.200 s");
assert.equal(formatGap(null), "—");

// ---------------------------------------------------------------- the history page
const sess = (n, over = {}) => ({
  started: 1_700_000_000 + n * 86_400, ended: 1_700_000_300 + n * 86_400, session_type: 1, laps: 4, valid_laps: 4, key_lap_id: 100 + n,
  best: 92 - n * 0.4, best_lap_id: 200 + n, best_lap_number: 2, median: 92.6 - n * 0.4, consistency: { spread: 0.21, laps: 4, detrended: false },
  track_temp: 30 + n, sectors: [28 - n * 0.1, 36, n === 1 ? null : 28], improvement: n ? { best: -0.4, median: -0.4 } : null,
  personal_best: true, note: n === 1 ? { setup_name: "Low wing", text: "rear ARB +1" } : null, ...over,
});
const history = {
  track_name: "Imola", car_model: "Oreca 07", driver: { id: 1, name: "Me", own: true }, valid_laps_only: false,
  car_models: [{ car_model: "Oreca 07", laps: 12 }, { car_model: "Porsche 963", laps: 3 }],
  sessions: [sess(0), sess(1), sess(2, { consistency: null, track_temp: null })],
  summary: { sessions: 3, laps: 12, best: 91.2, best_lap_id: 202, sectors: [27.8, 36, 28], ideal: 91.8 },
  goal: { track_name: "Imola", car_model: "Oreca 07", target_time: 91.0, sector_times: null, best: 91.2, gap: 0.2, reached: false, progress_pct: 60,
    sectors: [{ sector: 1, best: 27.8, gap: 0.07, estimated: true }, { sector: 2, best: 36, gap: 0.09, estimated: true }, { sector: 3, best: 28, gap: 0.04, estimated: true }], ideal: 91.8, ideal_gap: 0.8 },
};
const series = chartSeries(history.sessions);
assert.equal(series.best.length, 3);
assert.equal(series.best[1][2].lap, 201, "a click on a point opens the best lap of that session");
assert.equal(series.spread.length, 2, "no consistency value for a session without one");
assert.equal(series.temp.length, 2);
assert.equal(series.sectors[2].length, 2, "a missing sector is left out");
assert.equal(series.sectors[0][0][1] >= 0, true);
assert.match(series.best[1][2].label, /Low wing/);
assert.equal(sessionTypeLabel(10), "Race");
assert.equal(noteSummary({ setup_name: "A", text: "b" }), "A — b");

const app = document.getElementById("app");
drawHistory(app, history);
assert.ok(app.querySelector(".goal__bar"), "goal progress bar");
assert.ok(app.querySelectorAll("svg.stint-chart").length >= 3, "main, sector and consistency charts");
const rows = app.querySelectorAll(".training-table tbody tr");
assert.equal(rows.length, 3);
assert.match(rows[0].textContent, /3|Race|Practice/, "newest session first");
assert.ok(rows[1].querySelector(".training-better"), "faster than the previous session is marked");
assert.match(rows[1].textContent, /Low wing/, "the note sits next to the improvement");
assert.ok(rows[0].querySelector("a.lap-time").getAttribute("href").startsWith("/analysis/"), "the best lap opens the lap analysis");
assert.match(app.textContent, /estimated/i, "estimated sector gaps are labelled");
assert.ok(app.querySelector("select"), "a car switch when several cars were driven");

// a team mate's history: no goal, no editing
const mate = document.createElement("div");
drawHistory(mate, { ...history, driver: { id: 2, name: "Mate", own: false }, goal: null, valid_laps_only: true });
assert.equal(mate.querySelector(".goal"), null);
assert.equal([...mate.querySelectorAll("button")].some((b) => /Add set-up note|Edit/.test(b.textContent)), false);

// an empty history
const empty = document.createElement("div");
drawHistory(empty, { ...history, sessions: [], summary: { sessions: 0, laps: 0 }, goal: null });
assert.match(empty.textContent, /No sessions/);

// ---------------------------------------------------------------- the note: edit, save, delete
const noteBox = sessionNoteBox({ lapId: 7, note: null, editable: true });
document.body.appendChild(noteBox);
noteBox.querySelector("button").click();
noteBox.querySelector("input").value = "  Hard tyres ";
noteBox.querySelector("textarea").value = "wing 7";
[...noteBox.querySelectorAll("button")].find((b) => b.textContent === "Save").click();
await settle();
const put = calls.find((c) => c.method === "PUT" && c.path.endsWith("session-note"));
assert.deepEqual(put.body, { lap_id: 7, setup_name: "Hard tyres", text: "wing 7" });
assert.match(noteBox.textContent, /Hard tyres/);
assert.match(noteBox.textContent, /wing 7/);
const readOnly = sessionNoteBox({ lapId: 7, note: null, editable: false });
assert.equal(readOnly.textContent, "", "nothing to show and nothing to edit");
const loading = sessionNoteBox({ lapId: 9, editable: true });   // no note given: asks the server
await settle();
assert.match(loading.textContent, /Loaded/);

// ---------------------------------------------------------------- the goal: input, save, card
let changed = null;
const box = goalBox({ trackName: "Imola", carModel: "Oreca 07", goal: null, best: 92.4, editable: true, onChange: (g) => { changed = g; } });
box.querySelector("button").click();
const time = box.querySelector("input");
time.value = "1:31.500";
[...box.querySelectorAll("button")].find((b) => b.textContent === "Save").click();
await settle();
const goalPut = calls.find((c) => c.method === "PUT" && c.path === "/api/v1/goals");
assert.deepEqual(goalPut.body, { track_name: "Imola", car_model: "Oreca 07", target_time: 91.5, sector_times: null });
assert.equal(changed.target_time, 91.5);
assert.match(box.textContent, /1:31\.500/);
// bad input is refused before anything is sent
const before = calls.length;
box.querySelector("button").click();
box.querySelector("input").value = "soon";
[...box.querySelectorAll("button")].find((b) => b.textContent === "Save").click();
await settle();
assert.equal(calls.length, before);
assert.match(box.textContent, /Enter the lap time/);

const card = goalsCard();
document.body.appendChild(card);
await settle();
assert.equal(card.hidden, false);
assert.equal(card.querySelector("a").getAttribute("href"), "/training/imola/oreca-07");

console.log("V105_TRAINING-OK");
