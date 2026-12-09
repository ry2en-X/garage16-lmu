// V1.0.5 WP-F — dashboard: "My Sessions" (one row per session, opening to its laps, paging), the session
// report and its share button, "Your Best" in compact groups (Garage16 Best column only when needed),
// the single-lap table behind a switch (loaded only then), the fallback without the sessions endpoint.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import fs from "node:fs";

const html = fs.readFileSync(new URL("../../web/index.html", import.meta.url), "utf8").replace(/<script[^>]*><\/script>/g, "");
const dom = new JSDOM(html, { url: "https://garage16.example/#/dashboard", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
localStorage.setItem("garage16_language", "en");

const NOW = Math.floor(Date.now() / 1000);
const mkSession = (n, extra = {}) => ({
  key_lap_id: 100 + n, track_name: n % 2 ? "Le Mans" : "Monza", car_model: "499P (2025)", session_type: 10, kind: "race",
  started: NOW - 86400 * n, ended: NOW - 86400 * n + 300, lap_count: 3, valid_count: 3, best: 91.0 + n, best_lap_id: 90 + n,
  median: 92.5, stdev: 0.35, clean_laps: 3,
  laps: [{ id: 98 + n, n: 1, t: 93.0, v: true }, { id: 90 + n, n: 2, t: 91.0 + n, v: true }, { id: 100 + n, n: 3, t: 93.5, v: false }], ...extra,
});
const TOTAL = 12;
const REPORT = {
  key_lap_id: 101, track_name: "Le Mans", car_model: "499P (2025)", kind: "race", started: NOW - 3600, lap_count: 3, valid_count: 3,
  best: 91.2, best_lap_id: 91, median: 92.5, stdev: 0.35, personal_best: 91.0, prior_best: 91.0, gap_to_pb: 0.2, improvement: null,
  new_pb: false, first_time: false, sectors: [{ sector: 1, best: 27.3, delta: 0.06 }], strongest_sector: { sector: 1, best: 27.3, delta: 0.06 },
};
let sectionState = { report: REPORT, share: { teams: [{ id: 3, name: "Red Team" }], shared: [] } };
let sessionsOk = true;
const calls = [];
const posts = [];
globalThis.fetch = async (url, init = {}) => {
  const u = new URL(url, "http://x");
  const p = u.pathname;
  calls.push(p + u.search);
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), headers: { get: () => null }, json: async () => body, text: async () => JSON.stringify(body) });
  if (p === "/api/v1/dashboard/sessions") {
    if (!sessionsOk) return json({ detail: "nope" }, 500);
    const offset = Number(u.searchParams.get("offset") || 0);
    const limit = Number(u.searchParams.get("limit") || 10);
    const rows = Array.from({ length: TOTAL }, (_, i) => mkSession(i + 1)).slice(offset, offset + limit);
    return json({ total: TOTAL, offset, sessions: rows, ...(offset === 0 ? sectionState : {}) });
  }
  if (p === "/api/v1/dashboard/session-report/share") {
    posts.push(JSON.parse(init.body));
    return json({ queued: [3], already_shared: [] });
  }
  if (p === "/api/v1/laps") return json([{ id: 5, track_name: "Le Mans", car_name: "499P", car_model: "499P (2025)", lap_number: 1, lap_time: 91.5, is_valid: true, uploaded_at: "2026-11-01T10:00:00", data_level: "full" }]);
  if (p === "/api/v1/public/catalog/venues") return json([{ venue: "Le Mans (Sarthe)", lap_count: 5, layouts: [{ track_name: "Le Mans", lap_count: 5 }] }]);
  if (p === "/api/v1/public/drivers/1") return json({ driver_id: 1, display_name: "Mika", total_laps: 5, tracks_driven: 2, cars_driven: 1, teams: [], recent_activity: [], personal_records: PRS });
  if (p === "/api/v1/teams/mine") return json([]);
  return json({ detail: `unexpected ${p}` }, 404);
};
const iso = (daysAgo) => new Date(Date.now() - daysAgo * 86400000).toISOString();
let PRS = [
  { track_name: "Monza", car_name: "#1", car_class: "Hypercar", car_model: "499P", lap_time: 100.1, set_at: iso(30), class_best_time: 100.1 },
  { track_name: "Le Mans", car_name: "#1", car_class: "Hypercar", car_model: "499P", lap_time: 210.0, set_at: iso(2), class_best_time: 210.0 },
  { track_name: "Le Mans", car_name: "#2", car_class: "GT3", car_model: "911 GT3 R", lap_time: 230.0, set_at: iso(5), class_best_time: 230.0 },
];
const settle = (ms = 40) => new Promise((r) => setTimeout(r, ms));
const text = (n) => n.textContent.replace(/\s+/g, " ").trim();
const { store } = await import("../../web/js/core/state.js");
store.setSession({ driverId: 1, displayName: "Mika", viaCookie: true });
const { renderDashboard, groupByTrack, isOwnRecord, bestPerTrackAndClass } = await import("../../web/js/pages/dashboard.js");
const { shortDate } = await import("../../web/js/pages/dashboard_sessions.js");
const { setLanguage } = await import("../../web/js/core/i18n.js");
const app = document.getElementById("app");

// ---------------------------------------------------------------- short dates
const d = Math.floor(new Date(new Date().getFullYear(), 10, 4, 12).getTime() / 1000);
assert.equal(shortDate(d), "Nov 4", "English: Nov 4");
setLanguage("de");
assert.equal(shortDate(d), "4.11.", "German: 4.11.");
setLanguage("en");
assert.equal(shortDate(null), "—");

// ---------------------------------------------------------------- "Your Best": groups, newest first, column
const rows = bestPerTrackAndClass(PRS);
assert.deepEqual(groupByTrack(rows).map((g) => [g.track_name, g.rows.map((r) => r.car_class)]),
  [["Le Mans", ["Hypercar", "GT3"]], ["Monza", ["Hypercar"]]], "the track driven last first; inside it the newest entry first");
assert.ok(rows.every(isOwnRecord));

// ---------------------------------------------------------------- dashboard with sessions
await renderDashboard(app);
await settle();
assert.ok(!calls.includes("/api/v1/laps"), "the single laps are not loaded until asked for");
assert.equal(calls.filter((c) => c.startsWith("/api/v1/dashboard/sessions")).length, 1, "ONE request for report and sessions");
const best = app.querySelector(".best-table");
assert.deepEqual([...best.querySelectorAll("thead th")].map((th) => text(th)), ["Class", "Car", "Your time", "Set", ""], "no Garage16 Best column while every row is your record");
assert.deepEqual([...best.querySelectorAll("tbody tr.best-table__group")].map((tr) => text(tr)), ["Le Mans (Sarthe)", "Monza"], "the track once per group");
assert.equal(best.querySelectorAll("tbody tr:not(.best-table__group)").length, 3, "one line per entry");
assert.equal(text(best.querySelector(".best-table__when")), shortDate(Date.parse(PRS[1].set_at) / 1000));
// the report
const report = app.querySelector(".report");
assert.ok(report, "session report on top");
assert.ok(text(report).includes("Le Mans (Sarthe)") && text(report).includes("499P (2025)") && text(report).includes("3 laps"));
assert.ok(text(report.querySelector('[data-report="gap"]')).includes("+0.200"), "gap to the personal best");
assert.ok(text(report).includes("Sector 1 (+0.060)"));
assert.equal(report.querySelector('a[href="/stints/lap/101"]').textContent, "Stint analysis →");
assert.equal(report.querySelector('a[href="/analysis/91"]').textContent, "Analyse best lap →");
// sessions: one row each, opening to the laps
const rowsEl = [...app.querySelectorAll("details.session")];
assert.equal(rowsEl.length, 10, "first page");
assert.ok(text(rowsEl[0]).includes("Le Mans") && text(rowsEl[0]).includes("Race"));
assert.equal(rowsEl[0].querySelector('.session__links a[href="/stints/lap/101"]').textContent, "Stint analysis");
assert.equal(rowsEl[0].querySelector('.session__links a[href="/analysis/91"]').textContent, "Lap analysis");
assert.equal(rowsEl[0].querySelectorAll(".session__laps tbody tr").length, 3, "the laps come with the answer");
assert.ok(text(rowsEl[0].querySelector('[data-col="spread"]')).includes("±0.35 s"));
assert.ok(text(app).includes("10 of 12 sessions"));
// paging
const more = app.querySelector('[data-more="sessions"]');
more.click();
await settle();
assert.equal(app.querySelectorAll("details.session").length, 12);
assert.ok(calls.includes("/api/v1/dashboard/sessions?limit=10&offset=10"));
assert.equal(app.querySelector('[data-more="sessions"]'), null, "no button once everything is shown");
assert.ok(text(app).includes("12 of 12 sessions"));
// the switch loads the single laps once
const mode = (m) => app.querySelector(`[data-mode="${m}"]`);
mode("laps").click();
await settle();
assert.equal(calls.filter((c) => c === "/api/v1/laps?limit=200").length, 1);
assert.ok(app.querySelector("#fTrack") && app.querySelectorAll(".timing-table:not(.best-table) tbody tr").length === 1);
mode("sessions").click();
mode("laps").click();
await settle();
assert.equal(calls.filter((c) => c === "/api/v1/laps?limit=200").length, 1, "loaded once");
// share
const share = app.querySelector('[data-report="share"]');
assert.ok(share, "share button: a team with a Discord channel");
share.click();
await settle();
assert.deepEqual(posts, [{ key_lap_id: 101 }]);
assert.ok(app.querySelector('[data-report="shared"]') && !app.querySelector('[data-report="share"]'));

// ---------------------------------------------------------------- no team channel / already shared / not own records / new PB
sectionState = { report: { ...REPORT, new_pb: true, improvement: 0.4, gap_to_pb: 0 }, share: { teams: [], shared: [] } };
PRS = [{ ...PRS[0], class_best_time: 99.0, class_best_driver_name: "Nito" }, PRS[1]];
app.innerHTML = "";
await renderDashboard(app);
await settle();
assert.equal(app.querySelector('[data-report="share"]'), null, "no button without a team Discord channel");
assert.ok(text(app.querySelector('[data-report="pb"]')).includes("New personal best: 0.400 s faster"));
assert.deepEqual([...app.querySelectorAll(".best-table thead th")].map((th) => text(th)).slice(0, 5), ["Class", "Car", "Your time", "Garage16 Best", "Set"], "shown as soon as one row is not your record");
sectionState = { report: REPORT, share: { teams: [{ id: 3, name: "Red Team" }], shared: [3] } };
app.innerHTML = "";
await renderDashboard(app);
await settle();
assert.ok(app.querySelector('[data-report="shared"]') && !app.querySelector('[data-report="share"]'), "already shared: no second button");

// ---------------------------------------------------------------- fallback: old server
sessionsOk = false;
calls.length = 0;
app.innerHTML = "";
await renderDashboard(app);
await settle();
assert.equal(app.querySelector(".report"), null);
assert.ok(app.querySelector("#fTrack"), "the single laps as before");
assert.ok(text(app.querySelector(".quick-action")).includes("Le Mans (Sarthe)"));

console.log("V105_DASHBOARD-OK");
process.exit(0);
