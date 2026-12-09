// V1.0.5 — the Stint Analyzer's forecast and trends (F1/E1 of the V1.0.5 analysis), in jsdom.
//   * real laps from garage16.de (08.12.2026): Indianapolis/963 showed "+10 laps 1:12.474" with a
//     best lap of 1:18.210, Monza/499P a stint start in its warm-up phase — neither may give a
//     forecast now, and nothing may ever be faster than the driver's best on the combination
//   * warm-up laps (tyre age 1 and 2; without tyre age: the place in the stint) stay out of every line
//   * a forecast only with 8 clean laps and a slope whose 95 % range does not contain 0; the band
//     holds the uncertainty of the slope; held at the best lap ("capped")
//   * real tyre wear (+0.05 s per lap over 20 laps) gives a plausible forecast
//   * "n.s." instead of a number for a trend that is not significant (stint table, compare, pace)
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/stints", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.localStorage.setItem("garage16_language", "en");

const S = await import("../../web/js/stints/stats.js");
const { loadCharts } = await import("../../web/js/stints/ui.js");
const { forecastSection, forecastFor, noForecastText } = await import("../../web/js/stints/section_plan.js");
await loadCharts();

const text = (node) => node.textContent.replace(/\s+/g, " ").trim();
const close = (a, b, eps) => assert.ok(Math.abs(a - b) <= eps, `${a} != ${b} (± ${eps})`);

// ---------------------------------------------------------------- real laps (garage16.de, 08.12.2026)
// [lap id, lap number, lap time]; combination_best = the driver's best valid lap on track + car.
// The interface did not deliver the tyre age: the lap's place in the stint stands in for it.
const REAL = {
  indianapolis: { best: 78.21, laps: [[1915, 5, 80.168], [1916, 6, 79.566], [1917, 7, 78.743], [1918, 8, 78.293], [1919, 9, 78.21]] },
  monzaAfterPit: { best: 96.165, laps: [[1339, 18, 100.375], [1340, 19, 98.536], [1341, 20, 97.721], [1342, 21, 97.143], [1343, 22, 97.08], [1344, 23, 96.632], [1345, 24, 96.785], [1346, 25, 97.823], [1347, 26, 96.753], [1348, 27, 97.353], [1349, 28, 97.252], [1350, 29, 96.854], [1351, 30, 96.725], [1352, 31, 96.755], [1353, 32, 96.457], [1354, 33, 97.486], [1355, 34, 96.463], [1356, 35, 96.838]] },
  monzaStart: { best: 96.165, laps: [[1327, 6, 98.05], [1328, 7, 99.204], [1329, 8, 98.706], [1330, 9, 97.67], [1331, 10, 97.014], [1332, 11, 96.574], [1333, 12, 96.372], [1334, 13, 96.415], [1335, 14, 97.693], [1336, 15, 97.432]] },
  paulRicardLate: { best: 110.325, laps: [[1776, 20, 110.897], [1777, 21, 112.282], [1780, 24, 112.315], [1782, 27, 111.028], [1783, 28, 111.61], [1784, 29, 110.384], [1785, 30, 112.202], [1786, 31, 112.93], [1787, 32, 111.555]] },
};
const realLaps = (c, withAge = false) => c.laps.map(([id, n, time], i) => ({ id, lap_number: n, lap_time: time, stint: 1, flags: [], is_valid: true, ...(withAge ? { tyre_age: i + 1 } : {}) }));
const all = (laps) => new Set(laps.map((l) => l.id));

// the old rule (5 clean laps, warm-up laps in the line, no significance) really gave the bad number
{
  const laps = realLaps(REAL.indianapolis);
  const old = S.theilSen(laps.map((_, i) => i + 1), laps.map((l) => l.lap_time));
  const plus10 = old.intercept + old.slope * (laps.length + 10);
  assert.ok(plus10 < REAL.indianapolis.best - 5, `the fixture reproduces the bug (${plus10.toFixed(3)})`);
}

for (const [name, c] of Object.entries(REAL)) {
  for (const withAge of [false, true]) {
    const laps = realLaps(c, withAge);
    const fc = S.forecastStint(laps, all(laps), 1, { floor: c.best });
    assert.equal(fc.ok, false, `${name}: no forecast from these laps`);
    assert.equal(fc.warmup, 2, `${name}: the first two laps are warm-up laps`);
    for (const p of fc.points || []) assert.ok(p.lap_time >= c.best && p.low >= c.best, `${name}: never faster than the best`);
  }
}
const indy = S.forecastStint(realLaps(REAL.indianapolis), all(realLaps(REAL.indianapolis)), 1, { floor: REAL.indianapolis.best });
assert.equal(indy.reason, "too_few");
assert.equal(indy.n, 3);
assert.equal(indy.needed, 8);
assert.match(noForecastText(indy), /No forecast yet: 3 clean laps in the last stint after the warm-up laps, at least 8 needed/);
const monzaStart = S.forecastStint(realLaps(REAL.monzaStart), all(realLaps(REAL.monzaStart)), 1, { floor: REAL.monzaStart.best });
assert.equal(monzaStart.reason, "no_trend", "8 laps, but the range of the slope contains 0");
assert.equal(monzaStart.n, 8);
assert.ok(monzaStart.ci[0] < 0 && monzaStart.ci[1] > 0);
assert.equal(monzaStart.faster, true);
assert.equal(noForecastText(monzaStart), "No stable trend yet – you are still getting faster (warm-up phase).");
const monzaPit = S.forecastStint(realLaps(REAL.monzaAfterPit), all(realLaps(REAL.monzaAfterPit)), 1, { floor: REAL.monzaAfterPit.best });
assert.equal(monzaPit.reason, "no_trend");
assert.equal(monzaPit.n, 16);
// the same stint WITH the two warm-up laps would have been "significant" (−0.075 s/lap): they made the trend
{
  const laps = realLaps(REAL.monzaAfterPit);
  const withWarmup = S.theilSen(laps.map((_, i) => i + 1), laps.map((l) => l.lap_time));
  assert.ok(S.isSignificant(withWarmup.ci) && withWarmup.slope < 0);
  const deg = S.degradation(laps, all(laps), 1);
  assert.ok(deg.ok && deg.significant === false && deg.n === 16, JSON.stringify(deg));
}

// ---------------------------------------------------------------- significance
assert.equal(S.isSignificant([0.01, 0.05]), true);
assert.equal(S.isSignificant([-0.3, -0.01]), true);
assert.equal(S.isSignificant([-0.1, 0.2]), false);
assert.equal(S.isSignificant(null), false);
assert.equal(S.isSignificant([NaN, 1]), false);

// ---------------------------------------------------------------- synthetic: real tyre wear
const noise = (i) => { const x = Math.sin(i * 12.9898 + 4.1) * 43758.5453; return x - Math.floor(x) - 0.5; };
function stint(n, perLap, { warm = true, base = 100, scatter = 0.2, stintNo = 1, idFrom = 1, age = true } = {}) {
  return Array.from({ length: n }, (_, k) => {
    const i = k + 1;
    return { id: idFrom + k, lap_number: idFrom + k, stint: stintNo, flags: [], is_valid: true, ...(age ? { tyre_age: i } : {}),
      lap_time: base + perLap * i + noise(idFrom + k) * scatter + (warm && i <= 2 ? 1.6 - 0.6 * i : 0) };
  });
}
const wear = stint(20, 0.05);
const fcWear = S.forecastStint(wear, all(wear), 1, { floor: 99.5 });
assert.ok(fcWear.ok && fcWear.estimated, JSON.stringify(fcWear));
assert.equal(fcWear.n, 18);
assert.equal(fcWear.warmup, 2);
close(fcWear.slope, 0.05, 0.01);
assert.ok(S.isSignificant(fcWear.ci) && fcWear.ci[0] > 0);
const [p1, p5, p10] = fcWear.points;
assert.deepEqual(fcWear.points.map((p) => p.tyre_age), [21, 25, 30]);
close(p10.lap_time, 100 + 0.05 * 30, 0.15);                         // plausible: the true value is 101.5
assert.ok(p10.low <= 101.5 && 101.5 <= p10.high, "the band holds the true value");
assert.ok(p10.high - p10.low > p1.high - p1.low, "the band grows with every lap ahead (slope uncertainty)");
assert.ok(p5.high - p5.low > p1.high - p1.low);
assert.ok(fcWear.points.every((p) => !p.capped && p.low < p.lap_time && p.lap_time < p.high));
assert.ok(p1.lap_time > Math.min(...wear.slice(2).map((l) => l.lap_time)), "a slower forecast than the laps so far");
// band = scatter band + the slope range turned around the middle of the laps
{
  const pivot = S.median(wear.slice(2).map((l) => l.tyre_age));
  const d = 30 - pivot;
  const spread = Math.max(1.5 * 1.4826 * S.theilSen(wear.slice(2).map((l) => l.tyre_age), wear.slice(2).map((l) => l.lap_time)).spread, 0.05);
  close(p10.high - p10.lap_time, spread + (fcWear.ci[1] - fcWear.slope) * d, 1e-9);
  close(p10.lap_time - p10.low, spread + (fcWear.slope - fcWear.ci[0]) * d, 1e-9);
}
// 7 clean laps after the warm-up laps are not enough
const short = stint(9, 0.05);
assert.equal(S.forecastStint(short, all(short), 1).reason, "too_few");
// laps of an old client (no tyre age): the place in the stint stands in — same result
const basic = stint(20, 0.05, { age: false });
const fcBasic = S.forecastStint(basic, all(basic), 1);
assert.ok(fcBasic.ok && fcBasic.warmup === 2);
close(fcBasic.slope, fcWear.slope, 1e-12);
// a filtered lap still counts for the place in the stint (an out-lap is lap 1 of the stint)
const withOut = stint(20, 0.05, { age: false });
withOut[0].flags = ["outlap"];
const cleanOut = S.cleanIds(withOut);
assert.ok(!cleanOut.has(withOut[0].id));
assert.equal(S.forecastStint(withOut, cleanOut, 1).warmup, 1, "lap 2 is the only clean warm-up lap");
// no range of the slope (same tyre age again and again): no forecast
const flat = Array.from({ length: 9 }, (_, k) => ({ id: 300 + k, stint: 1, flags: [], tyre_age: k < 7 ? 3 : 4, lap_time: 100 + (k % 3) * 0.1 }));
const fcFlat = S.forecastStint(flat, all(flat), 1);
assert.equal(fcFlat.ok, false);
assert.ok(["no_range", "too_few"].includes(fcFlat.reason), fcFlat.reason);
// noise only: no trend, no forecast, the neutral text
const still = stint(20, 0, { scatter: 0.6 });
const fcStill = S.forecastStint(still, all(still), 1);
assert.equal(fcStill.reason, "no_trend");
if (!fcStill.faster) assert.match(noForecastText(fcStill), /change less than they scatter/);

// ---------------------------------------------------------------- never faster than the best
// a significant improvement (lighter car: −0.12 s per lap) runs into the driver's best
const quicker = stint(20, -0.12, { warm: false, scatter: 0.1 });
const bestEver = 97.9;
const fcQuick = S.forecastStint(quicker, all(quicker), 1, { floor: bestEver });
assert.ok(fcQuick.ok);
assert.ok(fcQuick.slope < 0 && S.isSignificant(fcQuick.ci));
assert.ok(fcQuick.points.every((p) => p.lap_time >= bestEver && p.low >= bestEver && p.high >= bestEver));
assert.equal(fcQuick.points[2].capped, true, "+10 laps would be under the best lap");
assert.equal(fcQuick.points[2].lap_time, bestEver);
assert.ok(fcQuick.line_at_last >= bestEver);
// without a floor the same line goes under it (that is what the floor is for)
assert.ok(S.forecastStint(quicker, all(quicker), 1).points[2].lap_time < bestEver);
// the old array form of the 4th argument still works
assert.deepEqual(S.forecastStint(wear, all(wear), 1, [2]).points.map((p) => p.laps_ahead), [2]);

// ---------------------------------------------------------------- trends: degradation and the session trend
const twoStints = [...stint(10, 0.08, { stintNo: 1, idFrom: 1 }), ...stint(10, 0.08, { stintNo: 2, idFrom: 11 })];
const deg1 = S.degradation(twoStints, all(twoStints), 1);
assert.ok(deg1.ok && deg1.n === 8 && deg1.warmup === 2 && deg1.significant === true);
const trend = S.sessionTrend(twoStints, all(twoStints));
assert.equal(trend.warmup, 4, "the warm-up laps of both tyre sets are left out");
assert.equal(trend.n, 16);
const pace = S.paceSummary(twoStints, all(twoStints));
assert.equal(pace.trend.n, 16);
assert.ok(pace.consistency && pace.consistency.n === 20, "the consistency still uses every clean lap");
assert.equal(S.sessionTrend(stint(5, 0.05), all(stint(5, 0.05))), null, "3 laps after the warm-up: no trend");

// ---------------------------------------------------------------- the forecast section
function session(laps, { best = null, sessionBest = null } = {}) {
  return {
    laps, stints: [{ number: 1, lap_ids: laps.map((l) => l.id), first_lap: 1, last_lap: laps.length, laps: laps.length }],
    summary: { combination_best: best, best: sessionBest }, session_type: 10, track_name: "Monza", car_model: "Ferrari 499P",
  };
}
// Monza stint start: the warm-up text, folded
{
  const laps = realLaps(REAL.monzaStart);
  const node = forecastSection({ data: session(laps, { best: REAL.monzaStart.best }), clean: all(laps) });
  assert.match(text(node), /No stable trend yet – you are still getting faster \(warm-up phase\)\./);
  assert.match(text(node), /its 95 % range \([−-]?\d\.\d{3} … \d\.\d{3}\) includes 0/);
  assert.equal(node.getAttribute("data-collapsed"), "true", "a section without a forecast asks to be folded");
  assert.equal(node.querySelector("table"), null, "no forecast table");
}
// Indianapolis: too few laps, never a lap time in the section
{
  const laps = realLaps(REAL.indianapolis);
  const node = forecastSection({ data: session(laps, { best: REAL.indianapolis.best }), clean: all(laps) });
  assert.match(text(node), /No forecast yet: 3 clean laps/);
  assert.doesNotMatch(text(node), /1:1\d\.\d{3}/, "no lap time is forecast");
}
// tyre wear: the table, the range, the trend with its range
{
  const node = forecastSection({ data: session(wear, { best: 99.5 }), clean: all(wear) });
  assert.equal(node.getAttribute("data-collapsed"), null);
  const rows = [...node.querySelectorAll("tbody tr")].map((r) => [...r.children].map((c) => c.textContent));
  assert.deepEqual(rows.map((r) => r[0]), ["+1", "+5", "+10"]);
  assert.match(rows[2][2], /^1:41\.[45]\d\d$/);
  assert.match(text(node), /without the warm-up laps/);
  assert.match(text(node), /Trend \+0\.0\d\d s\/lap, 95 % range \(0\.0\d\d … 0\.0\d\d\)/);
  assert.doesNotMatch(text(node), /Held at/);
  assert.ok(node.querySelector("svg"));
}
// held at the best lap on the combination — and without it at least at the session's best
{
  const node = forecastSection({ data: session(quicker, { best: bestEver }), clean: all(quicker) });
  assert.match(text(node), /Held at your best lap on this track with this car \(1:37\.900\)/);
  const info = forecastFor(session(quicker, { sessionBest: 97.95 }), all(quicker));
  assert.equal(info.floor.combination, false);
  assert.equal(info.floor.value, 97.95);
  assert.ok(info.fc.points.every((p) => p.lap_time >= 97.95));
  const node2 = forecastSection({ data: session(quicker, { sessionBest: 97.95 }), clean: all(quicker) });
  assert.match(text(node2), /Held at the best lap of this session \(1:37\.950\)/);
  // no summary at all: the best valid lap of the session
  const info3 = forecastFor(session(quicker), all(quicker));
  assert.equal(info3.floor.value, Math.min(...quicker.map((l) => l.lap_time)));
}

// ---------------------------------------------------------------- "n.s." in the trend displays
const { slopeText } = await import("../../web/js/stints/ui.js");
assert.equal(slopeText({ ok: true, slope: -0.19, ci: [-0.46, 0.17], significant: false }).textContent, "n.s.");
assert.match(slopeText({ ok: true, slope: -0.19, ci: [-0.46, 0.17], significant: false }).title, /−0\.190 s · 95 % range: -0\.460 to 0\.170 s/);
assert.equal(slopeText({ ok: true, slope: 0.052, ci: [0.04, 0.06], significant: true }).textContent, "+0.052 s");
assert.equal(slopeText({ slope: 0.052, ci: [0.04, 0.06], significant: true }, { perLap: true }).textContent, "+0.052 s/lap");
assert.equal(slopeText({ ok: false }).textContent, "—");
{
  const { stintsSection } = await import("../../web/js/stints/section_tyres.js");
  const { paceSection } = await import("../../web/js/stints/section_pace.js");
  const monza = realLaps(REAL.monzaAfterPit, true);
  const data = { ...session(monza), pit_stops: [], tyre_sets: [] };
  data.stints[0] = { ...data.stints[0], reasons: ["session_start"], compound: null, tyre_set: 1, wear_left_start: null, wear_left_end: null, duration_s: 1700 };
  const st = stintsSection({ data, clean: all(monza) });
  assert.ok([...st.querySelectorAll("td")].some((td) => td.textContent === "n.s."), "the stint table says n.s. for Monza");
  const { createChartGroup } = await import("../../web/js/core/chart_core.js");
  const pace = paceSection({ data, state: { window: 5, paceMode: "time" }, clean: all(monza), rerender: () => {}, group: createChartGroup() });
  const trendStat = [...pace.querySelectorAll(".sess__stat")].find((n) => /^Trend/.test(n.textContent));
  assert.equal(trendStat.querySelector(".sess__stat-value").textContent, "n.s.");
  const wearData = { ...session(wear), pit_stops: [], tyre_sets: [] };
  const pace2 = paceSection({ data: wearData, state: { window: 5, paceMode: "time" }, clean: all(wear), rerender: () => {}, group: createChartGroup() });
  assert.match([...pace2.querySelectorAll(".sess__stat")].find((n) => /^Trend/.test(n.textContent)).textContent, /\+0\.0\d\d s\/lap \(0\.0\d\d … 0\.0\d\d\)/);
}
// the session list card: the server's trend replaces the old least-squares number
{
  const { sessionTrendStat } = await import("../../web/js/pages/stints.js");
  const mk = () => { const c = document.createElement("div"); c.innerHTML = '<div class="sess__stat"><div class="sess__stat-label">Trend</div><div class="sess__stat-value">−0.519 s/lap</div></div>'; return c; };
  const c1 = mk();
  sessionTrendStat(c1, { trend: { per_lap: -0.519, ci: [-0.8, 0.1], laps: 6, significant: false } });
  assert.equal(c1.querySelector(".sess__stat-value").textContent, "n.s.");
  const c2 = mk();
  sessionTrendStat(c2, { trend: { per_lap: 0.0512, ci: [0.04, 0.06], laps: 18, significant: true } });
  assert.equal(c2.querySelector(".sess__stat-value").textContent, "+0.051 s/lap");
  const c3 = mk();
  sessionTrendStat(c3, { trend: null });
  assert.equal(c3.querySelector(".sess__stat-value").textContent, "—");
  const c4 = mk();
  sessionTrendStat(c4, {});
  assert.equal(c4.querySelector(".sess__stat-value").textContent, "−0.519 s/lap", "an old server: unchanged");
}

console.log("V105_STINTS_FORECAST-OK");
