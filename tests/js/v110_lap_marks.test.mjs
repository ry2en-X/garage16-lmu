// V1.1 (B1): every own lap can be picked wherever laps are chosen, marked by ONE component (badge with symbol and
// text, muted time, the reason in words), filtered all / valid / invalid with the choice in the address (?validity=),
// and the browser's own statistics leave laps out that do not count.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><main id="app"></main></body>`, { url: "http://localhost/dashboard", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
globalThis.Event = dom.window.Event;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.HTMLCanvasElement.prototype.getContext = () => null;
const settle = (ms = 50) => new Promise((r) => setTimeout(r, ms));
const text = (n) => n.textContent.replace(/\s+/g, " ");
const at = (path) => window.history.replaceState(null, "", path);
const app = document.getElementById("app");

const TRACK_LIMIT = { code: "edge_exceeded", kind: "track_limits", severity: "invalid", text: "beyond the track edge", at: 1520, until: 1580, corner: 5 };
const marks = {
  ok: { is_valid: true, review_status: null, lap_time_source: "lmu", counts: true, reasons: [] },
  invalid: { is_valid: false, review_status: null, lap_time_source: "lmu", counts: false, reasons: [TRACK_LIMIT] },
  held: { is_valid: true, review_status: "held", lap_time_source: "lmu", counts: false, reasons: [] },
  pending: { is_valid: true, review_status: "pending", lap_time_source: "lmu", counts: true, reasons: [] },
  not_scored: { is_valid: true, review_status: "not_scored", lap_time_source: "lmu", counts: false, reasons: [] },
  measured: { is_valid: false, review_status: null, lap_time_source: "measured", counts: false, reasons: [{ code: "no_lap_time", kind: "no_lap_time", severity: "invalid", text: "x" }] },
};
const lap = (id, time, kind = "ok", extra = {}) => ({ id, track_name: "Le Mans", car_name: "#7", car_model: "499P", lap_number: id, lap_time: time, uploaded_at: "2026-10-10T10:00:00", data_level: "full", ...marks[kind], ...extra });
// the invalid and the measured lap are the FASTEST: they must never be anybody's best
const LAPS = [lap(1, 210.0), lap(2, 200.0, "invalid"), lap(3, 201.0, "held"), lap(4, 202.0, "not_scored"), lap(5, 199.0, "measured")];

const calls = [];
const answers = {};
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://x");
  calls.push(u);
  const json = (body, status = 200) => ({ ok: status < 400, status, headers: { get: () => null }, json: async () => body, text: async () => JSON.stringify(body) });
  const answer = answers[u.pathname] && answers[u.pathname](u);
  if (answer) return json(answer.body ?? answer, answer.status || 200);
  return json({ detail: `unexpected ${u.pathname}` }, 404);
};
const wanted = (u) => u.searchParams.get("validity");
const filtered = (laps, u) => laps.filter((l) => !wanted(u) || l.is_valid === (wanted(u) === "valid"));
const asked = (path) => calls.filter((u) => u.pathname === path);

const { store } = await import("../../web/js/core/state.js");
store.setSession({ driverId: 1, displayName: "Me", viaCookie: true });
const M = await import("../../web/js/core/lap_mark.js");

// ---------------------------------------------------------------- the one component
assert.deepEqual(Object.values(marks).map((m) => M.lapState(m)), [null, "invalid", "review", "review", "not_scored", "measured"]);
assert.equal(M.lapState({ v: false }), "invalid", "dashboard session rows call it v");
assert.equal(M.lapState({ is_valid: true, counts: false }), "not_counted", "a team mate's lap: no reasons, only that");
const badges = ["invalid", "held", "not_scored", "measured"].map((k) => M.lapBadge(marks[k]));
assert.deepEqual(badges.map(text), ["✕Invalid", "?In review", "⊘Not scored", "≈Measured time"], "each with its own symbol and text");
assert.equal(new Set(badges.map((b) => b.className)).size, 4, "and its own look");
assert.equal(M.lapBadge(marks.ok), null);
assert.equal(M.lapReason(marks.invalid), "Track limits, corner 5");
assert.equal(M.lapReason({ ...marks.invalid, reasons: [], invalid_reason: ["pit"] }), "pit", "an answer without reasons");
assert.match(M.lapTimeNode(lap(2, 200, "invalid")).className, /lap-time--muted/);
assert.doesNotMatch(M.lapTimeNode(lap(1, 200)).className, /muted/);
assert.doesNotMatch(M.lapTimeNode(lap(1, 200, "pending")).className, /muted/, "pending still counts");
assert.deepEqual(LAPS.filter((l) => M.matchesValidity(l, "invalid")).map((l) => l.id), [2, 5]);
assert.deepEqual(LAPS.filter((l) => M.matchesValidity(l, "valid")).map((l) => l.id), [1, 3, 4]);
assert.equal(M.readValidity("?validity=drop"), "all");

// ---------------------------------------------------------------- the browser's statistics (Stint Analyzer)
const S = await import("../../web/js/stints/stats.js");
const rows = [200, 201, 190].map((time, i) => ({ id: i + 1, lap_time: time, flags: i === 2 ? ["not_counted"] : [] }));
assert.deepEqual([...S.cleanIds(rows)], [1, 2], "a waiting lap is in no trend and no forecast");
assert.ok(S.SWITCHABLE_FLAGS.includes("not_counted"));
const { FLAG_LABELS } = await import("../../web/js/stints/ui.js");
assert.equal(FLAG_LABELS().not_counted, "not counted");
const { forecastFloor } = await import("../../web/js/stints/section_plan.js");
assert.equal(forecastFloor({ laps: [lap(1, 210), lap(3, 190, "held")], summary: {} }, new Set()).value, 210);

// ---------------------------------------------------------------- the lap picker (Lap 1 and Lap 2)
answers["/api/v1/laps"] = (u) => filtered(LAPS, u);
answers["/api/v1/laps/facets"] = () => ({ facets: [] });
const { renderLapPicker } = await import("../../web/js/pages/analysis_picker.js");
at("/analysis?validity=invalid&x=1");
renderLapPicker(app, { title: "Choose Lap 1", context: {}, onPick: () => {} });
await settle();
assert.equal(wanted(asked("/api/v1/laps").at(-1)), "invalid", "the linked filter is asked of the server");
assert.equal(app.querySelectorAll(".picker__row").length, 2);
assert.deepEqual([...app.querySelectorAll(".lapmark")].map((b) => b.dataset.mark), ["invalid", "measured"]);
assert.ok(text(app).includes("Track limits, corner 5"));
assert.equal(app.querySelectorAll(".picker__best").length, 0, "no best among laps that do not count");
app.querySelector('[data-validity="all"]').click();
await settle();
assert.equal(window.location.search, "?x=1", "all: the parameter is gone, the others stay");
assert.equal(app.querySelectorAll(".picker__row").length, 5);
assert.equal(app.querySelector(".picker__row--best .lap-time").textContent, "3:30.000", "the fastest COUNTING lap");
app.querySelector('[data-validity="valid"]').click();
await settle();
assert.equal(window.location.search, "?x=1&validity=valid");

// ---------------------------------------------------------------- the dashboard and its sessions
const session = (laps) => ({ track_name: "Le Mans", car_model: "499P", kind: "practice", started: 1790000000, lap_count: 5, best: 210, median: 210, stdev: 0, key_lap_id: 5, best_lap_id: 1,
  laps: laps.map((l) => ({ ...marks.ok, ...l, n: l.lap_number, t: l.lap_time, v: l.is_valid })) });
answers["/api/v1/dashboard/sessions"] = (u) => ({ sessions: [session(filtered(LAPS, u))], total: 1, report: null });
answers["/api/v1/public/drivers/1"] = () => ({ driver_id: 1, display_name: "Me", personal_records: [], recent_activity: [], teams: [] });
answers["/api/v1/teams/mine"] = () => [];
answers["/api/v1/public/catalog/venues"] = () => [];
const { renderDashboard } = await import("../../web/js/pages/dashboard.js");
at("/dashboard?validity=invalid");
app.innerHTML = "";
await renderDashboard(app);
await settle();
const table = () => [...app.querySelectorAll(".dash-sessions__body tbody tr")];
assert.equal(table().length, 2, "a linked filter shows the laps");
assert.deepEqual(table().map((tr) => tr.querySelector(".lapmark").dataset.mark), ["invalid", "measured"]);
assert.ok(text(table()[0]).includes("Track limits, corner 5"));
app.querySelector('[data-mode="sessions"]').click();
await settle();
assert.equal(wanted(asked("/api/v1/dashboard/sessions").at(-1)), "invalid");
assert.equal(table().length, 2);
assert.equal(app.querySelectorAll(".dash-sessions__body .lapmark").length, 2);
app.querySelector('[data-validity="all"]').click();
await settle();
assert.equal(table().length, 5);
assert.equal(window.location.search, "");

// ---------------------------------------------------------------- the Stint Analyzer: list and laps
const slist = (u, laps, more) => ({ own: true, driver_id: 1, drivers: [], has_more: more, next_before_id: more ? 9 : null,
  sessions: laps.length ? [{ key_lap_id: 5, track_name: "Le Mans", car_model: "499P", started: 1790000000, session_type: 1, lap_count: 5, laps, consistency: {} }] : [] });
// the newest block holds no matching session: the list goes on to the older one by itself
answers["/api/v1/stints/sessions"] = (u) => (u.searchParams.get("before_id") ? slist(u, filtered(LAPS, u), false) : slist(u, wanted(u) === "invalid" ? [] : filtered(LAPS, u), true));
const { renderStints } = await import("../../web/js/pages/stints.js");
at("/stints?validity=invalid");
app.innerHTML = "";
await renderStints(app);
await settle();
assert.deepEqual(asked("/api/v1/stints/sessions").map(wanted), ["invalid", "invalid"]);
assert.equal(app.querySelectorAll(".slist__row").length, 1);
assert.ok(text(app.querySelector('[data-col="laps"]')).includes("2 of 5"));
assert.equal(app.querySelector(".slist__title").getAttribute("href"), "/stints/lap/5?validity=invalid");

const { lapsSection } = await import("../../web/js/stints/section_compare.js");
const stintLaps = LAPS.map((l) => ({ ...l, stint: 1, tyre_age: 1, sector_times: [1, 2, 3], flags: l.is_valid ? (l.counts ? [] : ["not_counted"]) : ["invalid"] }));
const state = { validity: "invalid" };
const section = lapsSection({ data: { laps: stintLaps }, clean: S.cleanIds(stintLaps), state });
assert.equal(section.querySelectorAll("tbody tr").length, 2);
assert.equal(section.querySelectorAll("tbody .lapmark").length, 2);
assert.ok(text(section.querySelector("tbody tr")).includes("Track limits, corner 5"));
section.querySelector('[data-validity="all"]').click();
assert.equal(section.querySelectorAll("tbody tr").length, 5);

// ---------------------------------------------------------------- an unusable recording: the code, not an error page
answers["/api/v1/public/analysis/channels"] = () => ({ channels: [], default: [] });
answers["/api/v1/analysis/compare"] = () => ({ status: 422, body: { detail: "Lap is too short to analyse.", code: "telemetry_too_short", lap_id: 2 } });
answers["/api/v1/laps/2/analysis"] = () => ({ lap: lap(2, 200, "invalid"), telemetry: { usable: false, code: "telemetry_too_short" } });
const { renderAnalysis } = await import("../../web/js/pages/analysis.js");
at("/analysis?a=2");
app.innerHTML = "";
await renderAnalysis(app);
await settle();
const card = app.querySelector(".analysis-unusable");
assert.equal(card.dataset.code, "telemetry_too_short");
assert.ok(text(card).includes("The recorded stretch of this lap is too short to analyse."));
assert.ok(text(card).includes("3:20.000") && card.querySelector(".lapmark--invalid"), "the lap's time and mark are still shown");
assert.equal(app.querySelector(".notice--error"), null);

// ---------------------------------------------------------------- the analysis: notice, delta, map and charts
const { lapPlaces } = await import("../../web/js/analysis/model.js");
assert.deepEqual(lapPlaces({ laps: { a: lap(2, 200, "invalid"), b: lap(1, 210) } }).map((p) => [p.side, p.at, p.until, p.review]), [["a", 1520, 1580, false]]);
const N = 50;
const ramp = (v) => Array.from({ length: N }, (_, i) => v + i);
const header = (l, id) => ({ ...l, id, driver_id: id === 2 ? 1 : 9, driver_name: "D", car_class: "Hypercar", sector_times: [60, 60, 80] });
answers["/api/v1/analysis/compare"] = () => ({
  grid: { start: 0, step: 50, count: N }, laps: { a: header(lap(2, 200, "invalid"), 2), b: header(lap(1, 210), 1) },
  recording: { a: null, b: null }, delta: ramp(0), time: { a: ramp(0), b: ramp(0) },
  channels: Object.fromEntries(["speed", "throttle", "brake"].map((k) => [k, { label: k, unit: "", a: ramp(1), b: ramp(2) }])),
  unavailable: [], map: { x_a: ramp(0), y_a: ramp(0), x_b: null, y_b: null }, sectors: { a: [], b: [] }, corners: [],
});
answers["/api/v1/analysis/events"] = () => ({ track_limits: { a: null, b: null }, wheels: { a: [], b: [] } });
at("/analysis?a=2&b=1");
app.innerHTML = "";
await renderAnalysis(app);
await settle(120);
const top = app.querySelectorAll('[data-notice="lap-mark"]');
assert.equal(top.length, 1, "only the lap that does not count");
assert.ok(text(top[0]).includes("Lap 1:") && text(top[0]).includes("Invalid") && text(top[0]).includes("Track limits, corner 5"));
assert.ok(app.querySelector(".delta-widget .delta-marks .lapmark--invalid"), "said at the time difference");
assert.ok(app.querySelector(".analysis-summary .delta-marks .lapmark--invalid"));
assert.equal(app.querySelector('.chart[data-chart="delta"]').getAttribute("data-marks"), "1", "the place is marked on the charts");
assert.equal(app.querySelector('.chart[data-chart="speed"]').getAttribute("data-marks"), "1");
assert.ok(text(app.querySelector(".trackmap__places")).includes("Lap 1: Track limits, corner 5"), "and on the map");

// ---------------------------------------------------------------- German
const { setLanguage, initLanguage } = await import("../../web/js/core/i18n.js");
setLanguage("de");
await initLanguage();
assert.equal(M.lapReason(marks.invalid), "Streckenbegrenzung, Kurve 5");
assert.deepEqual(["invalid", "held", "not_scored", "measured"].map((k) => text(M.lapBadge(marks[k]))), ["✕Ungültig", "?In Prüfung", "⊘Nicht gewertet", "≈Gemessene Zeit"]);

console.log("V110_LAP_MARKS-OK");
process.exit(0);
