// stints/section_plan.js — the forecast of the last stint, and where the strategy calculator is.
// (V1.0.3: split out of pages/stints.js.)

import { ink } from "../core/theme.js";
import { el, formatLapTime } from "../core/format.js";
import { t } from "../core/i18n.js";
import * as S from "./stats.js";
import { card, chart, ciText, dash, estimateTag, f, fin, lapTime, measuredTag, note, signed, stintColor, table } from "./ui.js";
import { lapCounts } from "../core/lap_mark.js";

// V1.0.5: the lower limit of a forecast — the driver's best lap on this track with this car (from
// the server: summary.combination_best), else at least the best lap of this session.
export function forecastFloor(data, clean) {
  const s = data.summary || {};
  if (fin(s.combination_best) && s.combination_best > 0) return { value: s.combination_best, combination: true };
  const timesOf = (laps) => laps.map((l) => l.lap_time).filter((v) => fin(v) && v > 0);
  const valid = timesOf(data.laps.filter(lapCounts));
  const pool = valid.length ? valid : timesOf(data.laps.filter((l) => clean && clean.has(l.id)));
  const best = fin(s.best) && s.best > 0 ? s.best : (pool.length ? Math.min(...pool) : null);
  return { value: fin(best) ? best : null, combination: false };
}

// What the forecast of the last stint says — the forecast itself or why there is none.
export function forecastFor(data, clean) {
  const last = data.stints[data.stints.length - 1];
  if (!last) return null;
  const floor = forecastFloor(data, clean);
  return { last, floor, fc: S.forecastStint(data.laps, clean, last.number, { floor: floor.value }) };
}

// The text shown instead of a forecast (V1.0.5).
export function noForecastText(fc) {
  if (fc.reason === "too_few") return t("No forecast yet: {0} clean laps in the last stint after the warm-up laps, at least {1} needed.", [fc.n, fc.needed]);
  if (fc.reason === "no_trend" && fc.faster) return t("No stable trend yet – you are still getting faster (warm-up phase).");
  return t("No stable trend yet: the lap times of the last stint change less than they scatter, so there is no line to extend.");
}

export function forecastSection({ data, clean }) {
  const info = forecastFor(data, clean);
  if (!info) return null;
  const { last, floor, fc } = info;
  if (!fc.ok) {
    const parts = [note(noForecastText(fc))];
    if (fin(fc.slope) && fc.ci) {
      parts.push(note(t("Trend of the last stint: {0} s/lap; its 95 % range{1} includes 0.", [signed(fc.slope, 3, ""), ciText(fc.ci)])));
    }
    if (fc.warmup) parts.push(note(t("Left out as warm-up laps (first {0} laps on a tyre set): {1}.", [S.WARMUP_TYRE_AGE, fc.warmup])));
    return card(t("Forecast"), parts, { id: "stint-forecast", collapsed: true, summary: t("no forecast") });
  }
  const laps = data.laps.filter((l) => l.stint === last.number);
  // the clean laps the line is made of (a filtered in-/out-lap would only stretch the axis); the
  // warm-up laps are drawn too, but faded — they are not in the line
  const lineIds = new Set(S.stintTrendLaps(data.laps, clean, last.number).points.map((p) => p.lap.id));
  const actual = laps.map((l, i) => [S.tyreAgeOf(l, i), l.lap_time, { color: stintColor(last.number), faded: !lineIds.has(l.id) }, l])
    .filter((p) => clean.has(p[3].id)).map((p) => p.slice(0, 3));
  const ahead = fc.points;
  const svgChart = chart([
    { kind: "band", color: ink("#D8A83E"), band: [[fc.last_age, fc.line_at_last, fc.line_at_last], ...ahead.map((p) => [p.tyre_age, p.low, p.high])], label: t("forecast range"), format: (v) => formatLapTime(v) },
    { kind: "dots", points: actual, color: stintColor(last.number), label: t("measured"), format: (v) => formatLapTime(v) },
    { kind: "line", color: ink("#D8A83E"), dashed: true, label: t("forecast"), format: (v) => formatLapTime(v), points: [[fc.last_age, fc.line_at_last], ...ahead.map((p) => [p.tyre_age, p.lap_time])] },
  ], { legend: true, integerX: true, yFormat: (v) => formatLapTime(v), xLabel: t("tyre age (laps)"), yLabel: t("lap time"), title: t("Forecast of the last stint"), tooltipTitle: (x) => t("tyre age {0}", [x]),
    hlines: fin(floor.value) ? [{ y: floor.value, label: floor.combination ? t("your best here") : t("session best"), color: ink("#4CA771") }] : [] });
  const parts = [
    el("p", {}, [estimateTag(), " ", t("From the {0} clean laps of stint {1} (without the warm-up laps), if it goes on like this:", [fc.n, last.number])]),
    table([t("Laps ahead"), t("Tyre age"), t("Lap time"), t("Range")], ahead.map((p) => ({ cells: [`+${p.laps_ahead}`, String(p.tyre_age), lapTime(p.lap_time), `${lapTime(p.low)} – ${lapTime(p.high)}`] }))),
    svgChart,
    note(t("Trend {0} s/lap, 95 % range{1}. The range grows with every lap ahead: the band holds the scatter of the laps and the uncertainty of the slope.", [signed(fc.slope, 3, ""), ciText(fc.ci)])),
  ];
  if (ahead.some((p) => p.capped)) {
    parts.push(note(floor.combination
      ? t("Held at your best lap on this track with this car ({0}): the line alone would be faster than that.", [lapTime(floor.value)])
      : t("Held at the best lap of this session ({0}): the line alone would be faster than that.", [lapTime(floor.value)])));
  }
  parts.push(note(t("A straight line through the measured laps (Theil–Sen). It does not know about a tyre falling off a cliff, rain or traffic — the further ahead, the less reliable.")));
  return card(t("Forecast"), parts, { id: "stint-forecast" });
}

// V1.2: the calculator moved into the desktop client: it knows the running race, the virtual energy and the pit window.
export function strategySection() {
  return card(t("Strategy calculator"), [
    note(t("The calculator is part of the Garage16 client from version 1.2 on (button “Strategy”). There it knows energy and fuel of the running race, works out stops, pit window and filling, and shows them over the game.")),
    el("p", {}, [el("a", { href: "/download" }, t("Get the client"))]),
  ], { id: "stint-strategy" });
}
