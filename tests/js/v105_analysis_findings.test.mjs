// V1.0.5 WP-B — computed figures and texts of the analysis views:
//   * F2: the theoretical best shows the sector-based ideal as the main figure, the mini-sector figure
//     as an upper bound, and names laps by NUMBER and date (it showed the database id as "lap #1915")
//   * F3: under the delta chart — the measurement uncertainty of the calibrated delta and a late /
//     implausible recording start
//   * F6: differences in the corner table taken from the values as shown ("90 m / 86 m / +5 m");
//     a single lock-up gives a driving hint, brake bias (setup) only when it repeats (>= 3 of 5 laps)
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
dom.window.localStorage.setItem("garage16_language", "en");

const text = (node) => node.textContent.replace(/\s+/g, " ");

// ---------------------------------------------------------------- F2 theoretical best
const { idealParts, lapName } = await import("../../web/js/pages/sessions.js");

const RESULT = {
  best_lap_id: 1784, best_lap_time: 110.384, reference_lap_id: 1784, reference_lap_time: 110.384,
  time: 110.134, gain: 0.25, step: 50, segments: 12, laps_used: 30, fastest_laps: 4, within_pct: 1.5, clear_gains: 0,
  from_laps: { 1784: 8, 1915: 3, 1753: 1 },
  sector_ideal: { time: 110.255, gain: 0.129, sectors: [31.224, 33.126, 45.905], from_laps: [1784, 1590, 1759] },
  laps: { 1784: { lap_number: 29, recorded_at: 1764527880 }, 1915: { lap_number: 3, recorded_at: 1764527000 }, 1753: { lap_number: 18, recorded_at: null } },
};
const box = document.createElement("div");
idealParts(RESULT).forEach((p) => box.appendChild(p));
const shown = text(box);
// the sector-based ideal is the main figure ...
assert.equal(box.querySelector(".sess__ideal-main .lap-time").textContent, "1:50.255", shown);
assert.ok(shown.includes("−0.129 s") && shown.includes("Best S1 + S2 + S3 of your valid laps."), shown);
// ... the mini-sector figure an upper bound, with how it is made
assert.ok(shown.includes("Upper bound (mini-sectors): 1:50.134 (−0.250 s)"), shown);
assert.ok(shown.includes("Second-best time in each of 12 mini-sectors, from your 4 fastest laps (within 1.5 % of your best)."), shown);
// laps by number (and date), never "lap #<id>"
assert.ok(!/#\s?1915|#\s?1784/.test(shown), shown);
assert.ok(shown.includes("Lap 3 · "), shown);
assert.ok(shown.includes("Lap 18 (1 mini-sector)"), "without a date: the number alone");
assert.equal(lapName(4711, {}), "Lap ID 4711", "unknown lap: labelled as an id, not as a lap number");
const links = [...box.querySelectorAll(".sess__contrib a")].map((a) => a.getAttribute("href"));
assert.deepEqual(links, ["/analysis/1784", "/analysis/1784/vs/1915", "/analysis/1784/vs/1753"]);
// no mini-sector figure (laps without a time profile): the sector ideal plus the note
const only = document.createElement("div");
idealParts({ ...RESULT, time: undefined, gain: undefined, from_laps: undefined }).forEach((p) => only.appendChild(p));
assert.ok(text(only).includes("1:50.255") && text(only).includes("needs laps uploaded with server 0.9.3"));
// the best lap has no profile: the upper bound says what it is measured against
const other = document.createElement("div");
idealParts({ ...RESULT, reference_lap_id: 1759, reference_lap_time: 110.54 }).forEach((p) => other.appendChild(p));
assert.ok(text(other).includes("vs. 1:50.540, your best lap with a time profile"));

// ---------------------------------------------------------------- F3 delta notes
const { deltaNotes } = await import("../../web/js/analysis/insights.js");
assert.deepEqual(deltaNotes(null), []);
const imola = {
  delta_calibration: { official_s: -0.321, measured_s: -0.300, residual_s: -0.021, applied: true },
  start: { a: { start_offset_m: 2.0, clean_from_m: 2.0, late: false, implausible: false },
           b: { start_offset_m: 28.9, clean_from_m: 44.9, late: true, implausible: true } },
};
assert.deepEqual(deltaNotes(imola), [
  "Matched to the official lap times; measurement uncertainty ±0.021 s.",
  "Lap 2: the first metres of the recording are implausible (from 29 m) — compared from 45 m.",
]);
assert.deepEqual(deltaNotes({ delta_calibration: { residual_s: 0.0002, applied: true } }), [], "nothing worth saying");
assert.match(deltaNotes({ delta_calibration: { residual_s: 2.5, applied: false } })[0], /differs from the official lap times by 2\.500 s/);
assert.deepEqual(deltaNotes({ start: { a: { start_offset_m: 24.4, clean_from_m: 24.4, late: true, implausible: false } } }),
  ["Lap 1: the recording begins 24 m after the line."]);

// ---------------------------------------------------------------- F6 rounding and lock-up hints
const { metricDiff } = await import("../../web/js/analysis/corner_detail.js");
assert.equal(metricDiff("brake_len", 89.6, 85.5).text, "+4 m", "90 m − 86 m, not 4.1 rounded up to 5");
assert.equal(metricDiff("brake_len", 89.6, 84.9).text, "+5 m", "90 m − 85 m");
assert.equal(metricDiff("brake_len", 85.6, 86.4).text, "±0", "both shown as 86 m");
assert.equal(metricDiff("min", 95.04, 94.96).text, "±0", "95.0 vs 95.0 km/h");
assert.equal(metricDiff("min", 95.06, 94.94).text, "+0.2", "95.1 − 94.9");
assert.equal(metricDiff("brake_max", 98.6, 96.4).text, "+3", "99 % − 96 %: as many digits as shown");
assert.equal(metricDiff("decel_peak", 2.456, 2.444).text, "+0.02");
assert.equal(metricDiff("brake", null, 100), null);

const { cornerHints, coachingPlan, lockupRepeated, LOCK_SETUP } = await import("../../web/js/analysis/coaching.js");
const lapVals = (brake, min, throttle, exit) => ({ brake, min, throttle, exit, res: {} });
const corner = { n: 3, start: 900, end: 1500, apex: 1100, delta: 0.2, a: lapVals(1000, 95, 1400, 156), b: lapVals(1000, 95, 1400, 156) };
const once = cornerHints(corner, [{ at: 1050, wheel: "fr", peak: -40 }]);
assert.equal(once.length, 1);
assert.equal(once[0].kind, "lockup");
assert.ok(!/bias/i.test(once[0].text), "one lock-up: no setup advice");
assert.match(once[0].text, /^FR locks in the braking zone at 1\.05 km — press the brake a little less hard/);
assert.equal(LOCK_SETUP.min, 3);
assert.equal(lockupRepeated({ laps: 5, wheels: { fr: 2 } }, "fr"), false, "2 of 5: not yet");
assert.equal(lockupRepeated({ laps: 5, wheels: { fr: 3 } }, "fr"), true);
assert.equal(lockupRepeated({ laps: 8, wheels: { fr: 3 } }, "fr"), false, "only the last five laps count");
const repeated = cornerHints(corner, [{ at: 1050, wheel: "fr", peak: -40 }, { at: 1060, wheel: "fr", peak: -35 }], { laps: 5, wheels: { fr: 4 } });
assert.equal(repeated.length, 1, "one setup hint per wheel");
assert.equal(repeated[0].kind, "lockup_setup");
assert.match(repeated[0].text, /in 4 of your last 5 laps — less brake pressure, or move the brake bias to the rear\./);
const plan = coachingPlan([corner], [{ at: 1050, wheel: "fr", peak: -40 }]);
assert.equal(plan.losses[0].hints[0].kind, "lockup", "without a lock-up history: the driving hint");

console.log("V105_ANALYSIS_FINDINGS-OK");
