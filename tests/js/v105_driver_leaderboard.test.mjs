// V1.0.5 WP-E — driver page (one request, records grouped by track, model + livery, gap to the Garage16 Best,
// "Official laps"), readable track names with layout, leaderboard (default combination, period / team filter,
// fastest sectors, theoretical best, null sectors) in jsdom against a mocked API.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/leaderboard", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const VENUES = [
  { venue: "Monza", lap_count: 9, layouts: [{ track_name: "Autodromo Nazionale Monza", lap_count: 9, layout: "" }] },
  { venue: "Silverstone", lap_count: 12, layouts: [
    { track_name: "Silverstone Grand Prix Circuit - WEC", lap_count: 7, layout: "WEC" },
    { track_name: "Silverstone National Circuit", lap_count: 5, layout: "National" },
  ] },
  { venue: "Circuit de la Sarthe (Le Mans)", lap_count: 6, layouts: [
    { track_name: "Circuit de la Sarthe", lap_count: 5, layout: "" },
    { track_name: "Circuit de la Sarthe Mulsanne", lap_count: 1, layout: "Mulsanne" },
  ] },
];
const PROFILE = {
  driver_id: 7, display_name: "Moritz", total_laps: 1171, laps_all: 1424, laps_valid: 1318, tracks_driven: 2, cars_driven: 2,
  teams: [], recent_activity: [],
  personal_records: [
    { track_name: "Silverstone Grand Prix Circuit - WEC", track_display: "Silverstone · WEC", car_name: "499P Custom Team 2026 #397", car_model: "Ferrari 499P", car_class: "Hypercar", lap_time: 100.5, set_at: "2026-12-01T10:00:00", class_best_time: 100.0, class_best_driver_id: 3, class_best_driver_name: "Nito" },
    { track_name: "Silverstone Grand Prix Circuit - WEC", car_name: "R-ace GP 2026 #85:ELMS", car_model: "Oreca 07", car_class: "LMP2 ELMS", lap_time: 99.0, set_at: "2026-11-30T10:00:00", class_best_time: 99.0, class_best_driver_id: 7, class_best_driver_name: "Moritz" },
    { track_name: "Autodromo Nazionale Monza", car_name: "Ferrari", car_model: "Ferrari", car_class: "Hypercar", lap_time: 90.0, set_at: "2026-11-01T10:00:00", class_best_time: null },
  ],
  progress: { combos: [{ track_name: "Autodromo Nazionale Monza", car_model: "Ferrari 499P", car_name: "499P Custom Team 2026 #397", car_class: "Hypercar", laps: 4, last_day: "2026-11-01" }], selected: { track_name: "Autodromo Nazionale Monza", car_model: "Ferrari 499P" }, days: [{ day: "2026-11-01", best: 90 }, { day: "2026-11-02", best: 89 }] },
};
let board = [];
let defaultBody = { track_name: "Silverstone Grand Prix Circuit - WEC", car_class: "Hypercar", drivers: 3, laps: 20, source: "busiest" };
let defaultFails = false;
const calls = [];
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://localhost");
  calls.push(u.pathname + u.search);
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: "x", json: async () => body, text: async () => JSON.stringify(body) });
  const p = u.pathname;
  if (p === "/api/v1/public/catalog/venues") return json(VENUES);
  if (p === "/api/v1/public/drivers/7") return json(PROFILE);
  if (p === "/api/v1/public/leaderboards/default") return defaultFails ? json({ detail: "old server" }, 404) : json(defaultBody);
  if (p === "/api/v1/public/activity") return json([{ driver_id: 1, driver_name: "A", track_name: "Autodromo Nazionale Monza", car_name: "x", lap_time: 100, uploaded_at: "2026-11-20T10:00:00" }]);
  if (p === "/api/v1/public/catalog/class-options") return json([{ name: "GT3", lap_count: 1 }, { name: "Hypercar", lap_count: 5 }]);
  if (p === "/api/v1/public/catalog/cars") return json(["Ferrari 499P"]);
  if (p === "/api/v1/teams/mine") return json([{ id: 4, name: "Hypermotion" }]);
  if (p.startsWith("/api/v1/public/leaderboards/")) return json(board);
  return json({ detail: `unexpected ${p}` }, 404);
};
const settle = (ms = 80) => new Promise((r) => setTimeout(r, ms));
const text = (n) => n.textContent.replace(/\s+/g, " ").trim();
const root = document.getElementById("root");

// ---------------------------------------------------------------- tracks.js
const { loadTrackNames, trackLabel, trackDisplay, layoutOptionLabel } = await import("../../web/js/core/tracks.js");
await loadTrackNames();
assert.equal(trackLabel("Silverstone Grand Prix Circuit - WEC"), "Silverstone · WEC");
assert.equal(trackLabel("Silverstone National Circuit"), "Silverstone · National");
assert.equal(trackLabel("Circuit de la Sarthe Mulsanne"), "Circuit de la Sarthe (Le Mans) · Mulsanne");
assert.equal(trackLabel("Circuit de la Sarthe"), "Circuit de la Sarthe (Le Mans)", "the plain layout: the venue alone");
assert.equal(trackLabel("Autodromo Nazionale Monza"), "Monza");
assert.equal(trackLabel("Never Heard Of It"), "Never Heard Of It", "unknown: as sent");
assert.equal(trackLabel("Silverstone National Circuit", "Server Name"), "Server Name", "the server's name wins");
assert.equal(trackDisplay("Silverstone", undefined, 2, "Silverstone National Circuit"), "Silverstone National Circuit", "an older server without layout names: the raw string");
assert.equal(layoutOptionLabel(VENUES[1].layouts[0], VENUES[1].layouts), "WEC");
assert.equal(layoutOptionLabel(VENUES[2].layouts[0], VENUES[2].layouts), "Circuit de la Sarthe", "no name: the raw string");

// ---------------------------------------------------------------- driver page
const { renderDriverProfile, groupRecords, gapCell } = await import("../../web/js/pages/driver.js");
await renderDriverProfile(root, 7);
await settle();
const profileCalls = calls.filter((c) => c.startsWith("/api/v1/public/drivers/7"));
assert.deepEqual(profileCalls, ["/api/v1/public/drivers/7?include=progress"], "profile, records and progress in ONE request");
const stats = text(root.querySelector(".card"));
assert.ok(stats.includes("1171"), stats);
assert.ok(stats.includes("Official laps"), stats);
assert.ok(stats.includes("1424 uploaded · 1318 valid"), stats);
assert.ok(root.querySelector('[title^="Official laps are valid laps"]'), "the explanation hangs on the label");
const h3 = [...root.querySelectorAll(".driver-records__group > summary .driver-records__track")].map(text);
assert.deepEqual(h3, ["Silverstone · WEC", "Monza"], "one block per track, in the order of the server");
assert.deepEqual([...root.querySelectorAll(".driver-records__group")].map((d) => d.open), [true, false], "the track driven last is open, the rest folded");
const tables = root.querySelectorAll("table.driver-records");
assert.equal(tables.length, 2);
const rows = [...tables[0].querySelectorAll("tbody tr")];
assert.equal(rows.length, 2);
assert.deepEqual([...rows[0].children[0].children].map(text), ["Ferrari 499P", "499P Custom Team 2026 #397"], "the model is the name, the livery sits below");
assert.equal(text(rows[0].children[3]), "+0.500");
assert.equal(text(rows[1].children[3]), "Garage16 Best", "the holder of the best: no gap");
assert.equal(rows[0].children[3].title.includes("Nito"), true);
assert.equal(text(tables[1].querySelector("tbody tr").children[0]), "Ferrari", "model = livery: shown once");
assert.equal(text(tables[1].querySelector("tbody tr").children[3]), "—", "no Garage16 Best known");
assert.ok(root.querySelector(".driver-progress select"), "the progress overview came with the profile");
assert.equal(calls.filter((c) => c.includes("/progress")).length, 0, "no request of its own for it");
assert.equal(text(root.querySelector(".driver-progress select option")), "Monza · Ferrari 499P (4)", "the car model, not the livery");
assert.equal(groupRecords([]).length, 0);
assert.equal(text(gapCell({ lap_time: 90, class_best_time: undefined })), "—");

// ---------------------------------------------------------------- leaderboard
const { renderLeaderboard, bestSectorValues, sectorCell, theoreticalCell } = await import("../../web/js/pages/leaderboard.js");
assert.deepEqual(bestSectorValues([{ sector_times: [30, 31, null] }, { sector_times: [29.5, 0, 33] }]), [29.5, 31, 33], "null and 0 are never a best");
assert.deepEqual(bestSectorValues([{ sector_times: [null, null, null] }]), [null, null, null]);
const cell = sectorCell({ sector_times: [30, null, 33] }, [30, 31, 33]);
assert.equal(text(cell), "30.000 · — · 33.000");
assert.deepEqual([...cell.querySelectorAll(".sector--best")].map(text), ["30.000", "33.000"]);
assert.equal(cell.querySelectorAll("span")[1].className, "", "a null sector is no best");
assert.equal(text(theoreticalCell({ lap_time: 90, theoretical_best: null })), "—");
assert.equal(text(theoreticalCell({ lap_time: 90, theoretical_best: 89.25, best_sectors: [29, 30, 30.25] })), "1:29.250");

board = [
  { driver_id: 1, driver_name: "A", lap_time: 90.5, sector_times: [30, 30, 30.5], best_sectors: [29.8, 30, 30.2], theoretical_best: 90.0, is_valid: true, uploaded_at: "2026-11-20T10:00:00", lap_id: 5 },
  { driver_id: 2, driver_name: "B", lap_time: 91.5, sector_times: [29.9, 31.6, null], best_sectors: [29.9, 31.6, null], theoretical_best: null, is_valid: true, uploaded_at: "2026-11-20T10:00:00" },
];
dom.window.localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 7, displayName: "Moritz", viaCookie: true }));
const { store } = await import("../../web/js/core/state.js");
store.setSession({ driverId: 7, displayName: "Moritz", viaCookie: true });
calls.length = 0;
const lb = document.createElement("div");
document.body.appendChild(lb);
await renderLeaderboard(lb);
await settle(120);
assert.ok(calls.includes("/api/v1/public/leaderboards/default?days=30"), "the start combination comes from the server");
assert.ok(!calls.some((c) => c.startsWith("/api/v1/public/activity")), "no activity request when the server answered");
assert.equal(lb.querySelector("#venueSelect").value, "Silverstone");
assert.equal(lb.querySelector("#layoutSelect").value, "Silverstone Grand Prix Circuit - WEC");
assert.deepEqual([...lb.querySelectorAll("#layoutSelect option")].map((o) => o.textContent.split(" · ")[0]), ["WEC", "National"], "the layouts by their short names");
assert.equal(lb.querySelector("#classSelect").value, "Hypercar");
assert.equal(text(lb.querySelector(".board-title")), "Silverstone · WEC · Hypercar");
assert.equal(window.location.pathname, "/leaderboard/silverstone-grand-prix-circuit-wec/hypercar");
const heads = [...lb.querySelectorAll("thead th")].map(text);
assert.ok(heads.includes("Theoretical best") && heads.includes("Sectors"), heads.join("|"));
const trs = [...lb.querySelectorAll("tbody tr")];
assert.deepEqual([...trs[0].querySelectorAll(".sector--best")].map(text), ["30.000", "30.500"], "A: S2 and S3 (B has none timed); S1 belongs to B");
assert.deepEqual([...trs[1].querySelectorAll(".sector--best")].map(text), ["29.900"]);
assert.ok(text(trs[1].querySelector(".sector-cells")).endsWith("—"), "the null sector shows a dash");
assert.equal(text(trs[0].querySelector(".lap-theory")), "1:30.000");
assert.equal(text(trs[1].querySelector(".lap-theory")), "—");
// filters
assert.ok(lb.querySelector("#periodSelect"));
const teamField = lb.querySelector("#teamSelect");
assert.ok(teamField.closest(".field").style.display !== "none", "signed in and in a team: the team choice shows");
assert.equal(text(teamField.querySelectorAll("option")[1]), "Only my team (Hypermotion)");
calls.length = 0;
const period = lb.querySelector("#periodSelect");
period.value = "30";
period.dispatchEvent(new window.Event("change"));
await settle();
assert.ok(calls.some((c) => c.startsWith("/api/v1/public/leaderboards/class/") && c.includes("days=30") && !c.includes("team_id")), calls.join(" "));
assert.ok(window.location.search.includes("days=30"), window.location.search);
teamField.value = "4";
teamField.dispatchEvent(new window.Event("change"));
await settle();
assert.ok(calls.some((c) => c.includes("days=30") && c.includes("team_id=4")), calls.join(" "));
assert.ok(window.location.search.includes("team=4") && window.location.search.includes("days=30"), window.location.search);
board = [];
period.value = "7";
period.dispatchEvent(new window.Event("change"));
await settle();
assert.equal(text(lb.querySelector(".empty-state")), "No valid laps for this filter.");

// signed out: no team choice; an old server (no default endpoint): the venue of the newest lap, as before
store.signOut();
defaultFails = true;
window.history.replaceState(null, "", "/leaderboard");
calls.length = 0;
const lb2 = document.createElement("div");
document.body.appendChild(lb2);
await renderLeaderboard(lb2);
await settle(120);
assert.equal(lb2.querySelector("#teamSelect").closest(".field").style.display, "none");
assert.ok(calls.some((c) => c.startsWith("/api/v1/public/activity")), "fallback: the newest activity");
assert.equal(lb2.querySelector("#venueSelect").value, "Monza");
assert.ok(!calls.some((c) => c.startsWith("/api/v1/teams/mine")), "no request for teams when signed out");
console.log("V105_DRIVER_LEADERBOARD-OK");
