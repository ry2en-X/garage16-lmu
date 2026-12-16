// V1.0.6 WP-4: car column, folding filters, training history axis / menu target, folding driver records.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/training", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
dom.window.GARAGE16_API_BASE_URL = "";
localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true }));
localStorage.setItem("garage16_lang", "en");

let combos = [];
const calls = [];
globalThis.fetch = async (url) => {
  const u = new URL(url, "http://x");
  calls.push(u.pathname + u.search);
  const json = (body) => ({ ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) });
  if (u.pathname === "/api/v1/public/drivers/1/progress") return json({ combos, selected: null, days: [] });
  if (u.pathname === "/api/v1/training/history") {
    return json({ track_name: u.searchParams.get("track_name"), car_model: u.searchParams.get("car_model"), driver: { id: 1, name: "Me", own: true },
      car_models: [{ car_model: "963", laps: 4 }], valid_laps_only: false, goal: null,
      summary: { sessions: 2, laps: 4, best: 90 }, sessions: [{ started: 1765000000, session_type: 0, laps: 2, best: 90, median: 91, key_lap_id: 1, best_lap_id: 1, track_temp: null, improvement: null, consistency: null, sectors: [], note: null, personal_best: true }] });
  }
  return { ok: false, status: 404, json: async () => ({ detail: "x" }), text: async () => "" };
};
const settle = (ms = 40) => new Promise((r) => setTimeout(r, ms));
const text = (n) => n.textContent.replace(/\s+/g, " ").trim();

const lb = await import("../../web/js/pages/leaderboard.js");
const tr = await import("../../web/js/pages/training.js");
const drv = await import("../../web/js/pages/driver.js");

// ---- the car of a ranked lap
const cell = lb.carCell({ car_model: "Porsche 963", car_name: "Porsche 963 #5 Team X" });
assert.deepEqual([...cell.children].map(text), ["Porsche 963", "Porsche 963 #5 Team X"], "model, livery small below");
assert.equal(text(lb.carCell({ car_model: "Ferrari", car_name: "Ferrari" })), "Ferrari", "livery equal to the model: once");
assert.equal(text(lb.carCell({ car_name: "#7 Old" })), "#7 Old", "no model: the name of the car");
assert.equal(lb.carCell({}), null, "nothing known: nothing shown");
const table = lb.renderTable([
  { driver_id: 1, driver_name: "A", lap_time: 90, sector_times: [30, 30, 30], is_valid: true, uploaded_at: "2026-09-28T10:00:00", car_model: "963", car_name: "963 #1" },
  { driver_id: 2, driver_name: "B", lap_time: 91, sector_times: [30, 30, 31], is_valid: true, uploaded_at: "2026-09-28T10:00:00" },
], { showCar: true });
const heads = [...table.querySelectorAll("thead th")].map(text);
assert.equal(heads[2], "Car");
assert.equal(table.querySelectorAll("tbody tr")[0].children.length, heads.length, "a cell per heading");
assert.equal(table.querySelectorAll("tbody tr")[1].children.length, heads.length, "also for a row without a car");
assert.ok(table.querySelector("td .lb-car--inline"), "the car below the driver name (phone)");
assert.ok(table.querySelector("td.col-date"), "the date does not wrap");
const noCar = lb.renderTable([{ driver_id: 1, driver_name: "A", lap_time: 90, sector_times: [], is_valid: true, uploaded_at: "2026-09-28T10:00:00", car_model: "963" }], { showCar: false });
assert.ok(![...noCar.querySelectorAll("thead th")].some((th) => text(th) === "Car"), "by exact car: the car is the title");
assert.deepEqual(lb.withLaps([{ name: "a", lap_count: 0 }, { name: "b", lap_count: 2 }, null]).map((o) => o.name), ["b"]);
assert.deepEqual(lb.withLaps(undefined), []);
assert.equal(lb.isNarrowScreen(), false, "jsdom has no matchMedia: wide");

// ---- the axis: dates, not #1
const day = (d, h = 12) => Date.UTC(2026, 11, d, h) / 1000;
const labels = tr.sessionAxisLabels([{ started: day(10, 9) }, { started: day(10, 18) }, { started: day(12) }, { started: day(10, 20) }, { started: null }]);
assert.ok(!labels.some((l) => l.includes("#")), labels.join("|"));
assert.equal(labels[1], `${labels[0]} · 2`, "second session of a day is told apart");
assert.equal(labels[3], `${labels[0]} · 3`);
assert.notEqual(labels[2], labels[0]);
assert.equal(labels[4], "");
const years = tr.sessionAxisLabels([{ started: Date.UTC(2025, 11, 30) / 1000 }, { started: Date.UTC(2026, 0, 2) / 1000 }]);
assert.ok(years[0].includes("25") && years[1].includes("26"), "sessions across years show the year");

// ---- history page: styled choice of track + car
const root = document.getElementById("root");
combos = [
  { track_name: "Fuji Speedway", car_model: "963", car_name: "x", laps: 4, last_day: "2026-12-10" },
  { track_name: "Monza", car_model: "499P", car_name: "y", laps: 3, last_day: "2026-12-01" },
];
await tr.renderTraining(root);   // no track in the address: the combination driven last
await settle();
assert.ok(calls.some((c) => c.startsWith("/api/v1/training/history?track_name=Fuji+Speedway") || c.startsWith("/api/v1/training/history?track_name=Fuji%20Speedway")), calls.join("\n"));
const pick = root.querySelector("#trainingCombo");
assert.ok(pick && pick.classList.contains("input"), "the choice is in the page style");
assert.equal(pick.options.length, 2);
assert.ok(root.querySelector("svg"), "charts drawn");

// ---- no combination at all: an explanation, not a dead end
root.innerHTML = "";
combos = [];
await tr.renderTraining(root);
await settle();
assert.ok(text(root).includes("No training history yet"), text(root));
assert.ok(root.querySelector('a[href="/circuits"]'));

// ---- driver page: one folding block per track
const groups = drv.groupRecords([
  { track_name: "Fuji", car_model: "963", car_name: "963", lap_time: 90, set_at: "2026-12-01T10:00:00" },
  { track_name: "Fuji", car_model: "499P", car_name: "499P", lap_time: 91, set_at: "2026-12-01T10:00:00" },
  { track_name: "Monza", car_model: "963", car_name: "963", lap_time: 80, set_at: "2026-12-01T10:00:00" },
]);
const first = drv.trackGroup(groups[0], true);
const second = drv.trackGroup(groups[1]);
assert.equal(first.tagName, "DETAILS");
assert.equal(first.open, true);
assert.equal(second.open, false);
assert.equal(first.querySelector("summary").tagName, "SUMMARY", "native: Enter / Space fold it");
assert.ok(text(first.querySelector("summary")).includes("2 records"), text(first.querySelector("summary")));
assert.ok(text(second.querySelector("summary")).includes("1 record"));
assert.equal(first.querySelectorAll("tbody tr").length, 2);

console.log("V106_WP4_PAGES-OK");
