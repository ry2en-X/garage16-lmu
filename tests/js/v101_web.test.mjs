// V1.0.1 (website pass, 17.11.2026) — landing page (features, sessions instead of single laps),
// leaderboard (loading notice instead of "pick a track", tracks/classes without laps in their own
// group, column headings), one track name everywhere (tracks.js), "Your Best" as a table.
//   node v101_web.test.mjs en|de
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import fs from "node:fs";

const lang = process.argv[2] === "de" ? "de" : "en";
const de = lang === "de";
const html = fs.readFileSync(new URL("../../web/index.html", import.meta.url), "utf8").replace(/<script[^>]*><\/script>/g, "");
const dom = new JSDOM(html, { url: "https://garage16.example/#/", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
localStorage.setItem("garage16_language", lang);

const VENUES = [
  { venue: "Portimão (Algarve)", lap_count: 40, layouts: [{ track_name: "Algarve International Circuit", lap_count: 40 }] },
  { venue: "Silverstone", lap_count: 11, layouts: [
    { track_name: "Silverstone National Circuit", lap_count: 6, layout: "National" },
    { track_name: "Silverstone Grand Prix Circuit - ELMS", lap_count: 5, layout: "ELMS" },
  ] },
  { venue: "Lusail International Circuit", lap_count: 0, layouts: [] },
];
const H = (min) => new Date(Date.UTC(2026, 10, 14, 20, 0) - min * 60000).toISOString();
const RECENT = [
  // Mika, Algarve, one session of three laps, the middle one a Garage16 Best
  { driver_id: 1, driver_name: "Mika", track_name: "Algarve International Circuit", car_name: "#7", car_model: "499P", lap_time: 99.9, uploaded_at: H(0), lap_id: 30, records: [] },
  { driver_id: 2, driver_name: "Nito", track_name: "Silverstone National Circuit", car_name: "#9", car_model: "963", lap_time: 61.2, uploaded_at: H(1), lap_id: 29, records: ["PR"] },
  { driver_id: 1, driver_name: "Mika", track_name: "Algarve International Circuit", car_name: "#7", car_model: "499P", lap_time: 99.1, uploaded_at: H(3), lap_id: 28, records: ["PR", "WR"] },
  { driver_id: 1, driver_name: "Mika", track_name: "Algarve International Circuit", car_name: "#7", car_model: "499P", lap_time: 99.5, uploaded_at: H(5), lap_id: 27, records: [] },
  // the next day's laps of Mika at the same track are another session (more than 90 min apart)
  { driver_id: 1, driver_name: "Mika", track_name: "Algarve International Circuit", car_name: "#7", car_model: "499P", lap_time: 100.4, uploaded_at: H(24 * 60), lap_id: 10, records: [] },
];

let releaseBoard;
const boardGate = new Promise((r) => { releaseBoard = r; });
const calls = [];
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://x");
  calls.push(u.pathname);
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => body, text: async () => JSON.stringify(body) });
  const p = u.pathname;
  if (p === "/api/v1/public/catalog/venues") return json(VENUES);
  if (p === "/api/v1/public/activity") return json(RECENT);
  if (p === "/api/v1/public/catalog/class-options") return json([{ name: "GT3", lap_count: 0 }, { name: "Hypercar", lap_count: 40 }, { name: "LMP3", lap_count: 2 }]);
  if (p === "/api/v1/public/catalog/cars") return json(["499P"]);
  if (p.startsWith("/api/v1/public/leaderboards/class/")) {
    await boardGate;
    return json([
      { driver_id: 1, driver_name: "Mika", lap_time: 99.1, sector_times: [30, 34, 35.1], is_valid: true, uploaded_at: H(3), lap_id: 28 },
      { driver_id: 2, driver_name: "Nito", lap_time: 99.6, sector_times: [30.2, 34.1, 35.3], is_valid: true, uploaded_at: H(3), lap_id: 21 },
    ]);
  }
  if (p === "/api/v1/public/drivers/1") return json({ driver_id: 1, display_name: "Mika", total_laps: 5, tracks_driven: 2, cars_driven: 1, teams: [], recent_activity: [],
    personal_records: [
      { track_name: "Algarve International Circuit", car_name: "#7", car_class: "Hypercar", car_model: "499P", lap_time: 99.1, set_at: H(3), class_best_time: 99.1, class_best_driver_id: 1, class_best_driver_name: "Mika" },
      // a second Hypercar at Algarve (slower: not shown) and a GT3 there — its own row, against the GT3 record
      { track_name: "Algarve International Circuit", car_name: "#8", car_class: "Hypercar", car_model: "963", lap_time: 100.3, set_at: H(4), class_best_time: 99.1, class_best_driver_id: 1, class_best_driver_name: "Mika" },
      { track_name: "Algarve International Circuit", car_name: "#91", car_class: "GT3", car_model: "911 GT3 R", lap_time: 112.4, set_at: H(9), class_best_time: 111.9, class_best_driver_id: 2, class_best_driver_name: "Nito" },
      { track_name: "Silverstone National Circuit", car_name: "#7", car_class: "Hypercar", car_model: "499P", lap_time: 62.0, set_at: H(60), class_best_time: 61.2, class_best_driver_id: 2, class_best_driver_name: "Nito" },
    ] });
  if (p === "/api/v1/teams/mine") return json([]);
  if (p === "/api/v1/public/stats") return json({ laps: 0, drivers: 0, tracks: 0, track_records: [], server_version: "1.0.4", links: {} });   // V1.0.4
  if (p === "/api/v1/laps") return json([{ id: 28, track_name: "Algarve International Circuit", car_name: "#7", car_model: "499P", lap_number: 3, lap_time: 99.1, is_valid: true, uploaded_at: H(3) }]);
  return json({ detail: `unexpected ${p}` }, 404);
};
const settle = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const text = (n) => n.textContent.replace(/\s+/g, " ").trim();
const app = document.getElementById("app");

// ---------------------------------------------------------------- tracks.js
await (await import("../../web/js/core/i18n.js")).initLanguage();   // V1.0.5: German texts load on demand
const { loadTrackNames, trackLabel, _resetTrackNames } = await import("../../web/js/core/tracks.js");
assert.equal(trackLabel("Algarve International Circuit"), "Portimão", "before loading: the short name (V1.0.6 WP-11), never blank");
assert.equal(trackLabel("Unknown Ring"), "Unknown Ring");
await loadTrackNames();
assert.equal(trackLabel("Algarve International Circuit"), "Portimão (Algarve)", "one layout: the venue name, like the leaderboard");
assert.equal(trackLabel("Silverstone National Circuit"), "Silverstone · National", "several layouts: the venue plus the layout (V1.0.5 WP-E; before: the LMU string)");
assert.equal(trackLabel("Unknown Ring"), "Unknown Ring");
const n = calls.filter((c) => c === "/api/v1/public/catalog/venues").length;
await loadTrackNames();
assert.equal(calls.filter((c) => c === "/api/v1/public/catalog/venues").length, n, "loaded once per page load");

// ---------------------------------------------------------------- landing: sessions
const { renderLanding, groupRecentSessions } = await import("../../web/js/pages/landing.js");
const sessions = groupRecentSessions(RECENT);
assert.equal(sessions.length, 3, "Mika today, Nito, Mika the day before");
assert.equal(sessions[0].laps, 3);
assert.equal(sessions[0].best.lap_time, 99.1);
assert.equal(sessions[0].best.lap_id, 28);
assert.deepEqual(sessions[0].records, ["WR", "PR"], "the session's records, Garage16 Best first");
assert.equal(sessions[2].laps, 1, "laps far apart are another session");

await renderLanding(app);
await settle();
const rows = [...app.querySelectorAll(".activity__row")];
assert.equal(rows.length, 3);
assert.ok(text(rows[0]).includes("Portimão (Algarve)"), "the venue name, not LMU's string");
assert.ok(text(rows[0]).includes(de ? "3 Runden" : "3 laps"));
assert.ok(text(rows[0]).includes("1:39.100"));
assert.equal(rows[0].querySelector(".activity__side a").getAttribute("href"), "/analysis/28", "the best lap of the session opens the analysis");
assert.equal(rows[0].querySelectorAll(".tag").length, 2);
assert.ok(text(rows[0].querySelector(".tag")).includes("Garage16 Best"));
assert.equal(app.querySelectorAll(".feature").length, 4, "four features, each with a drawing");
assert.equal(app.querySelectorAll(".feature svg.feature__art").length, 4);
assert.ok(text(app.querySelector(".features")).includes(de ? "Fahrlinien auf der Strecke" : "Racing lines on the track"));
// the features come before the activity; V1.0.4: the screenshots between them (no track records here:
// the server has none yet)
const h2 = [...app.querySelectorAll("h2")].map((h) => h.textContent);
assert.deepEqual(h2, de ? ["Was Garage16 kann", "So sieht es aus", "Letzte Aktivität"] : ["What Garage16 Does", "See it in action", "Recent Activity"]);
assert.deepEqual([...app.querySelectorAll(".screens img")].map((i) => i.getAttribute("src")),
  ["/img/screens/laptime.webp", "/img/screens/stints.webp", "/img/screens/leaderboard.webp"]);
assert.ok([...app.querySelectorAll(".screens img")].every((i) => i.getAttribute("alt")), "every screenshot is described");

// ---------------------------------------------------------------- leaderboard
app.innerHTML = "";
_resetTrackNames();
const { renderLeaderboard } = await import("../../web/js/pages/leaderboard.js");
window.location.hash = "#/leaderboard";
const rendering = renderLeaderboard(app);
await settle();
const loading = app.querySelector(".empty-state--loading");
assert.ok(loading, "while the table loads: a loading notice …");
assert.equal(text(loading), de ? "Rangliste wird geladen…" : "Loading standings…");
assert.ok(!text(app).includes(de ? "Wähle eine Strecke und eine Klasse" : "Pick a track and class"), "… not 'pick a track' although one is picked");
releaseBoard();
await rendering;
await settle();
assert.ok(!app.querySelector(".empty-state--loading"));
const venueSelect = app.querySelector("#venueSelect");
assert.equal(venueSelect.value, "Portimão (Algarve)", "the busiest track is chosen");
const groups = [...venueSelect.querySelectorAll("optgroup")];
assert.equal(groups.length, 1);
assert.equal(groups[0].label, de ? "Noch keine Runden" : "No laps yet");
assert.deepEqual([...groups[0].querySelectorAll("option")].map((o) => o.value), ["Lusail International Circuit"], "tracks nobody drove at the end");
const classSelect = app.querySelector("#classSelect");
assert.equal(classSelect.value, "Hypercar");
assert.equal(classSelect.querySelectorAll("optgroup").length, 0, "V1.0.6 WP-4: a class nobody drove is not offered");
assert.ok(![...classSelect.options].some((o) => o.value === "GT3"));
const heads = [...app.querySelectorAll(".timing-table thead th")].map((th) => th.textContent);
// V1.0.5 WP-E: a column "Theoretical best" sits between the sectors and the status
assert.deepEqual(heads.slice(6), de ? ["Theoretische Bestzeit", "Status", "Gefahren", "Analyse"] : ["Theoretical best", "Status", "Set", "Analysis"], "every column has a heading (V1.0.6 WP-4: + the car column)");
assert.equal(app.querySelector(".timing-table tbody tr .lap-gap").textContent, "—", "P1's gap");
assert.equal(text(app.querySelector(".board-title")), "Portimão (Algarve) · Hypercar");

// ---------------------------------------------------------------- dashboard: "Your Best" as a table
app.innerHTML = "";
const { store } = await import("../../web/js/core/state.js");
store.setSession({ driverId: 1, displayName: "Mika", viaCookie: true });
const { renderDashboard } = await import("../../web/js/pages/dashboard.js");
await renderDashboard(app);
await settle();
const best = app.querySelector(".best-table");
assert.ok(best, "Your Best is a table");
assert.ok(best.closest(".dash-grid__col--wide"), "over the full width");
// V1.0.1: one row per track AND class (the GT3 lap is no longer hidden behind the Hypercar)
// V1.0.5 WP-F: grouped by track (a heading row, the track name once), the track driven last first
assert.deepEqual([...best.querySelectorAll("tbody tr.best-table__group")].map((tr) => text(tr)), ["Portimão (Algarve)", "Silverstone · National"]);
const entryRows = [...best.querySelectorAll("tbody tr:not(.best-table__group)")];
assert.deepEqual(entryRows.map((tr) => [...tr.children].slice(0, 2).map((td) => text(td))), [
  ["Hypercar", "499P"],
  ["GT3", "911 GT3 R"],
  ["Hypercar", "499P"],
]);
// the last column heading row: Class, Car, Your time, Garage16 Best, Set, link (not every row is your record)
assert.deepEqual([...best.querySelectorAll("thead th")].map((th) => text(th)).slice(0, 5), de
  ? ["Klasse", "Fahrzeug", "Deine Zeit", "Garage16 Best", "Gefahren"] : ["Class", "Car", "Your time", "Garage16 Best", "Set"]);
const bestCells = entryRows.map((tr) => text(tr.children[3]));
assert.equal(bestCells[0], de ? "Dein Rekord" : "Your record", "own class record marked");
assert.equal(bestCells[1], "1:51.900 +0.500", "the GT3 lap against the GT3 record, not the Hypercar time");
assert.equal(bestCells[2], "1:01.200 +0.800");
// V1.0.2: a readable address — the track, the car model and "the class's best lap"
assert.equal(entryRows[1].querySelector("a").getAttribute("href"), "/analysis/algarve-international-circuit/911-gt3-r/vs/class-best");
const { parseAnalysisExtras } = await import("../../web/js/pages/analysis.js");
assert.equal(parseAnalysisExtras("#/analysis?quick=wr&track=X&model=Y&scope=class").scope, "class");
assert.equal(parseAnalysisExtras("#/analysis?quick=wr&track=X&scope=evil").scope, null);
assert.ok(text(app.querySelector(".quick-action")).includes("Portimão (Algarve)"));
assert.equal(app.querySelector("#fTrack option[value='Algarve International Circuit']").textContent, "Portimão (Algarve)", "the filter keeps LMU's value, shows the readable name");

console.log(`V101-WEB-${lang.toUpperCase()}-OK`);
process.exit(0);
