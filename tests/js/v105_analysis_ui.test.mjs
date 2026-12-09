// V1.0.5 WP-C: shorter load chain (compare does not wait for the catalog, brings health / events /
// corner history along), modulepreload per route, ready-made views, "?" explanations, the thin
// car-physics row, the Laps menu, corner history with date + outlier filter, lazy "Racing lines" text.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><head></head><body><div id="root"></div></body>`, { url: "http://localhost/analysis/1/vs/2", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
dom.window.GARAGE16_API_BASE_URL = "";
const escaped = [];
process.on("unhandledRejection", (e) => escaped.push(e));
dom.window.addEventListener("error", (e) => escaped.push(e.error || e.message));
const ctx = new Proxy({}, { get: (target, prop) => (prop in target ? target[prop] : () => {}), set(target, prop, value) { target[prop] = value; return true; } });
dom.window.HTMLCanvasElement.prototype.getContext = () => ctx;
dom.window.HTMLElement.prototype.getBoundingClientRect = function rect() {
  if (this.classList && this.classList.contains("awin-grid")) return { left: 0, top: 0, right: 732, bottom: 20000, width: 732, height: 20000 };
  return { left: 0, top: 0, width: 600, height: 120, right: 600, bottom: 120 };
};

const N = 100;
const ramp = (f) => Array.from({ length: N }, (_, i) => f(i));
const KEYS = { speed: "Speed", throttle: "Throttle", brake: "Brake", gear: "Gear", lat_g: "Lateral G", steering: "Steering" };
const CATALOG = { channels: Object.entries(KEYS).map(([key, label]) => ({ key, label, unit: "", group: "Speed & inputs", discrete: false, fixed_range: null })), default: [] };
const header = (id) => ({ id, driver_id: 1, driver_name: id === 1 ? "Me" : "Rival", track_name: "Le Mans", car_name: "#7", car_class: "Hypercar", car_model: "Ferrari 499P", lap_number: id, lap_time: 90 - id, sector_times: [30, 30, 30 - id], is_valid: true });
const included = {
  health: { a: { lap_id: 1, status: "good", checks: [], validation: { is_valid: true } }, b: { lap_id: 2, status: "good", checks: [], validation: { is_valid: true } } },
  events: { track_limits: { a: { status: "valid", findings: [], signals: [], review_status: null }, b: { status: "valid", findings: [], signals: [], review_status: null } }, wheels: { a: [], b: [] } },
  corner_history: { lap_id: 1, corners: [], laps: [] },
};
const calls = [];
let catalogGate = null;
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://x");
  calls.push({ path: u.pathname, params: u.searchParams, at: Date.now() });
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => body, text: async () => JSON.stringify(body) });
  if (u.pathname === "/api/v1/public/analysis/channels") {
    if (catalogGate) await catalogGate;
    return json(CATALOG);
  }
  if (u.pathname === "/api/v1/analysis/compare") {
    const requested = (u.searchParams.get("channels") || "").split(",").filter(Boolean);
    const channels = {};
    for (const key of requested) channels[key] = { label: KEYS[key] || key, unit: "", group: "Speed & inputs", discrete: false, fixed_range: null, a: ramp((i) => i), b: ramp((i) => i + 1) };
    const body = {
      grid: { start: 2, step: 12, count: N }, laps: { a: header(1), b: header(2) },
      recording: { a: { level: "full" }, b: { level: "full" } }, delta: ramp((i) => 0.001 * i), time: { a: ramp((i) => i), b: ramp((i) => i) },
      channels, unavailable: [], map: { mirrored: false, x_a: ramp((i) => Math.cos(i / 10) * 300), y_a: ramp((i) => Math.sin(i / 10) * 200), x_b: null, y_b: null },
      sectors: { a: [400, 800], b: [400, 800] }, corners: [], orientation: {}, analysis_version: 1,
    };
    if (u.searchParams.get("include")) body.included = included;
    return json(body);
  }
  return json({ detail: `unexpected ${u.pathname}` }, 404);
};

const { renderAnalysis } = await import("../../web/js/pages/analysis.js");
const { store } = await import("../../web/js/core/state.js");
const settle = (ms = 60) => new Promise((r) => setTimeout(r, ms));
store.setSession({ driverId: 1, displayName: "Me", viaCookie: true });
localStorage.clear();
const open = async () => { document.body.innerHTML = `<main class="panel" id="app"></main>`; const app = document.getElementById("app"); await renderAnalysis(app); await settle(80); return app; };

// ---- 1. compare is asked for at once (not after the catalog) and brings the extra answers
let release;
catalogGate = new Promise((r) => { release = r; });
calls.length = 0;
const pending = (async () => { document.body.innerHTML = `<main class="panel" id="app"></main>`; const app = document.getElementById("app"); await renderAnalysis(app); await settle(80); return app; })();
await settle(30);
const early = calls.filter((c) => c.path === "/api/v1/analysis/compare");
assert.equal(early.length, 1, "compare started while the channel catalog is still on its way");
assert.equal(early[0].params.get("include"), "health,events,corner_history");
assert.ok(calls.some((c) => c.path === "/api/v1/public/analysis/channels"), "the catalog travels in parallel");
release();
let app = await pending;
assert.ok(app.querySelector(".awin"), "the page drew");
for (const gone of ["/api/v1/analysis/events", "/api/v1/analysis/corner-history", "/health"]) {
  assert.ok(!calls.some((c) => c.path.includes(gone)), `no separate request: ${gone}`);
}
catalogGate = null;

// ---- 2. "?" explanations: hidden until asked for, touch friendly (a plain button)
const helps = [...app.querySelectorAll(".help-note")];
assert.ok(helps.length >= 2, "explanatory texts sit behind a ?");
const first = helps[0];
const btn = first.querySelector(".help-note__btn");
assert.equal(btn.getAttribute("aria-expanded"), "false");
assert.ok(first.querySelector(".help-note__text").hasAttribute("hidden"));
btn.click();
assert.equal(btn.getAttribute("aria-expanded"), "true");
assert.ok(!first.querySelector(".help-note__text").hasAttribute("hidden"));
btn.click();
assert.ok(first.querySelector(".help-note__text").hasAttribute("hidden"));

// ---- 3. the car-physics tile is a thin row until opened
const physics = () => app.querySelector('[data-type="physics"]');
assert.equal(physics().getAttribute("data-h"), "2", "closed: two rows, not an empty big box");
const rowsBefore = Number(app.querySelector(".awin-grid").style.getPropertyValue("--rows"));
const details = app.querySelector(".analysis-physics");
details.open = true;
details.dispatchEvent(new window.Event("toggle"));
await settle(30);
assert.equal(physics().getAttribute("data-h"), "9", "opened: room for the cards");
assert.ok(Number(app.querySelector(".awin-grid").style.getPropertyValue("--rows")) > rowsBefore);
const coaching = app.querySelector('[data-type="coaching"]');
assert.ok(Number(coaching.getAttribute("data-y")) >= Number(physics().getAttribute("data-y")) + 9, "tiles below moved down");
details.open = false;
details.dispatchEvent(new window.Event("toggle"));
await settle(20);
assert.equal(physics().getAttribute("data-h"), "2");
assert.equal(localStorage.getItem("garage16_analysis_layout"), null, "none of this is stored");

// ---- 4. ready-made views
const switchButtons = [...app.querySelectorAll(".analysis-views__btn")];
assert.deepEqual(switchButtons.map((b) => b.getAttribute("data-view")), ["overview", "braking", "exit", "setup"]);
assert.equal(app.querySelector('[data-view="overview"]').getAttribute("aria-pressed"), "true");
const typesBefore = [...app.querySelectorAll(".awin")].map((w) => w.getAttribute("data-type")).join();
app.querySelector('[data-view="braking"]').click();
await settle(100);
assert.equal(app.querySelector('[data-view="braking"]').getAttribute("aria-pressed"), "true");
assert.equal(localStorage.getItem("garage16_analysis_view"), "braking");
assert.equal(localStorage.getItem("garage16_analysis_layout"), null, "your own layout is not overwritten");
assert.equal(app.querySelector('[data-type="trackmap"] select').value, "brake", "the braking view colours the map by brake");
assert.notEqual([...app.querySelectorAll(".awin")].map((w) => w.getAttribute("data-type")).join(), typesBefore);
app.querySelector('[data-view="overview"]').click();
await settle(100);
assert.equal(localStorage.getItem("garage16_analysis_view"), null);
assert.equal([...app.querySelectorAll(".awin")].map((w) => w.getAttribute("data-type")).join(), typesBefore);

// ---- 5. the Laps menu (phone) groups the lap buttons
const menu = app.querySelector(".analysis-lapmenu");
assert.ok(menu && menu.querySelector(".analysis-lapmenu__toggle") && menu.querySelectorAll(".analysis-lapmenu__items .btn").length >= 3);
const toggle = menu.querySelector(".analysis-lapmenu__toggle");
toggle.click();
assert.ok(menu.classList.contains("analysis-lapmenu--open") && toggle.getAttribute("aria-expanded") === "true");
menu.querySelector(".analysis-lapmenu__items .btn").click();
assert.ok(!menu.classList.contains("analysis-lapmenu--open"), "a choice closes the menu");

// ---- 6. the racing-lines window says it loads on scrolling, not "Loading …"
const lineWait = app.querySelector('[data-type="line"] .linemap-slot__wait');
if (lineWait) assert.ok(!/^Loading/.test(lineWait.textContent), lineWait.textContent);

// ---- 7. corner history: when / which session, outliers left out
const { dropOutliers, historyFor, historySentences, historyWhen, sessionLabel } = await import("../../web/js/analysis/corner_detail.js");
const lapRow = (id, minSpeed, extra = {}) => ({ id, lap_number: 3, lap_time: 91, recorded_at: 1_765_000_000 + id * 86400, session_type: 10, corners: [[500, 480, minSpeed, 520, 150]], ...extra });
const history = { laps: [lapRow(1, 100), lapRow(2, 101), lapRow(3, 99), lapRow(4, 47.8), lapRow(5, 102)] };
const corner = { apex: 500, a: { brake: 485, min: 90, throttle: 530, exit: 140 } };
const rows = historyFor(corner, history);
assert.equal(rows.length, 4, "the spin (47.8 km/h, > 15 % below the median) is left out");
assert.deepEqual(rows.outliers.map((r) => r.lap.id), [4]);
assert.ok(!rows.some((r) => r.min < 60));
const sentence = historySentences(corner, rows).find((s) => /minimum speed was higher/.test(s));
assert.ok(sentence && /In 4 of your last 4 laps/.test(sentence), `the outlier does not count: ${sentence}`);
assert.equal(dropOutliers([{ min: 100 }, { min: 40 }]).outliers.length, 0, "fewer than three laps: no judgement");
assert.match(historyWhen(lapRow(7, 100)), /Race/);
assert.match(historyWhen(lapRow(7, 100)), /\d/, "a date");
assert.equal(sessionLabel(5), "Qualifying");
assert.equal(sessionLabel(1), "Practice");
assert.equal(historyWhen({}), "");

// ---- 8. modulepreload per route
const { preloadPage } = await import("../../web/js/core/router.js");
const before = document.querySelectorAll('link[rel="modulepreload"]').length;
const added = preloadPage("analysis");
assert.ok(added > 10, `the analysis modules are announced (${added})`);
const hrefs = [...document.querySelectorAll('link[rel="modulepreload"]')].map((l) => l.href);
assert.equal(hrefs.length, before + added);
assert.ok(hrefs.some((h) => h.endsWith("/analysis/charts.js")) && hrefs.some((h) => h.endsWith("/pages/analysis.js")));
assert.equal(preloadPage("analysis"), 0, "each module once");
assert.equal(preloadPage("no-such-page"), 0);

// ---- 9. views: pure
const { viewLayout, VIEW_IDS } = await import("../../web/js/analysis/views.js");
assert.deepEqual(VIEW_IDS, ["overview", "braking", "exit", "setup"]);
assert.equal(viewLayout("overview"), null);
const setup = viewLayout("setup", { validChannels: new Set(["lat_g", "speed"]) });
assert.ok(setup.widgets.some((w) => w.type === "tyres") && setup.widgets.some((w) => w.channel === "lat_g"));
assert.ok(!setup.widgets.some((w) => w.channel === "heave_front"), "channels the catalog lacks are dropped");

assert.deepEqual(escaped, [], "no JavaScript error escaped");
console.log("V105_ANALYSIS_UI-OK");
