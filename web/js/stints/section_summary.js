// stints/section_summary.js — V1.0.5 (B1): the head of a session — the five figures that matter
// (best, median, consistency, change per lap, fuel per lap) with up to three statements the data
// really carries — and the section bar that stays on screen (Overview · Pace · Tyres · Fuel ·
// Strategy · Compare · Laps). A statement is only made when it holds: a difference has to be larger
// than the scatter of the laps, a slope significant; otherwise it is left out, never guessed.

import { el } from "../core/format.js";
import { levelText, loadReferences, paceLevel, patchText, percentText, referenceTime, sourceNote } from "../core/references.js";
import { t } from "../core/i18n.js";
import * as S from "./stats.js";
import { ciText, dash, f, fin, lapTime, signed, slopeText, stat } from "./ui.js";

// The degradation shown in the head: the stint with the most laps in its line (the most reliable).
function mainDegradation(data, clean) {
  const degs = data.stints.map((st) => ({ stint: st.number, ...S.degradation(data.laps, clean, st.number) })).filter((d) => d.ok);
  return degs.length ? degs.reduce((a, b) => (b.n > a.n ? b : a)) : null;
}

// Pure: { figures: [{ key, label, value, title }], statements: [text] } — for the page and the tests.
export function sessionSummary(data, clean, { window = 5 } = {}) {
  const p = S.paceSummary(data.laps, clean, { window });
  const s = data.summary || {};
  const cleanLaps = data.laps.filter((l) => clean.has(l.id) && fin(l.lap_time));
  const fuel = S.median(cleanLaps.map((l) => l.fuel_used_l));
  const energy = S.median(cleanLaps.map((l) => l.energy_used_pct));
  const deg = mainDegradation(data, clean);
  const sigma = p && p.consistency ? p.consistency.sigma : null;
  const figures = [
    { key: "best", label: t("Best (clean)"), value: lapTime(p ? p.best : null) },
    { key: "median", label: t("Median"), value: lapTime(p ? p.median : null) },
    { key: "consistency", label: t("Consistency (trend removed)"), value: fin(sigma) ? `± ${sigma.toFixed(3)} s` : dash,
      title: t("Lap-to-lap spread around the trend line (robust): how evenly you drive, without the slow change from tyres and fuel.") },
    { key: "change", label: t("Change / lap"), value: deg ? slopeText(deg) : dash,
      title: deg ? t("Stint {0}: slope of the clean lap times over the tyre age, without the warm-up laps; n.s. = no trend.", [deg.stint]) : t("At least {0} clean laps after the warm-up laps needed.", [S.MIN_DEGRADATION_LAPS]) },
    fin(fuel) || !fin(energy)
      ? { key: "fuel", label: t("Fuel / lap"), value: f(fuel, 2, "L") }
      : { key: "fuel", label: t("Energy / lap"), value: f(energy, 2, "%") },
  ];

  const statements = [];
  // 1. against the driver's best on this track with this car (both measured)
  if (fin(s.combination_best) && fin(s.best)) {
    const gap = s.best - s.combination_best;
    statements.push(gap <= 0.0005
      ? t("Your best lap on this track with this car: {0} in this session.", [lapTime(s.best)])
      : t("Best lap {0} – {1} s off your best on this track with this car ({2}).", [lapTime(s.best), gap.toFixed(3), lapTime(s.combination_best)]));
  }
  // 2. consistency (needs the trend line: 4 clean laps)
  if (fin(sigma)) statements.push(t("Consistency ± {0} s over {1} clean laps (lap to lap, trend removed).", [sigma.toFixed(3), p.consistency.n]));
  // 3. the last 5 clean laps against the first 5 — only when the difference is larger than the
  //    scatter (1.6 × σ ≈ the 95 % range of the difference of two medians of 5) and at least 0.1 s
  const times = cleanLaps.map((l) => l.lap_time);
  if (times.length >= 10 && fin(sigma)) {
    const diff = S.median(times.slice(-5)) - S.median(times.slice(0, 5));
    if (Math.abs(diff) >= Math.max(0.1, 1.6 * sigma)) {
      statements.push(diff < 0
        ? t("Last 5 clean laps {0} s faster than the first 5 – warm-up phase or less fuel.", [Math.abs(diff).toFixed(2)])
        : t("Last 5 clean laps {0} s slower than the first 5.", [diff.toFixed(2)]));
    }
  }
  // 4. a significant slope
  if (deg && deg.significant) {
    statements.push(t("Stint {0}: {1} s per lap of tyre age (95 % range{2}), without the warm-up laps.", [deg.stint, signed(deg.slope, 3, ""), ciText(deg.ci)]));
  }
  return { figures, statements: statements.slice(0, 3), pace: p };
}

// V1.1: the median of the clean laps against the race pace of Ohne Speed — "Good, 0.9 s to Competitive". The
// slot stays empty without a median or a reference for this track and class.
export async function showPaceReference(slot, data, pace) {
  if (!pace || !(pace.median > 0) || !data.car_class) return;
  const refs = await loadReferences(data.track_name);
  const ref = refs && refs.byClass[data.car_class];
  const level = paceLevel(pace.median, ref);
  if (!level) return;
  slot.appendChild(el("div", { class: "ref-block" }, [
    el("p", { class: "ref-line" }, [`${t("Race pace")}: `, el("strong", {}, levelText(level))]),
    el("p", { class: "ref-source" }, [
      t("Median of the clean laps {0} = {1} of the 100% race pace ({2})", [lapTime(pace.median), percentText((pace.median / ref.race_pace[0].lap_time) * 100), referenceTime(ref.race_pace[0].lap_time)]),
      ` · ${patchText(ref)}`,
      ref.calculated ? ` · ${t("calculated reference, not driven")}` : null,
      ` · ${t("The level only means something at a consistent pace.")}`,
    ]),
    sourceNote(refs.source, [ref]),
  ]));
}

export function summaryCard(data, clean, state) {
  const { figures, statements, pace } = sessionSummary(data, clean, { window: state.window });
  const reference = el("div", { class: "stint-summary__reference" });
  showPaceReference(reference, data, pace);
  return el("section", { class: "card stint-card stint-summary", id: "stint-summary" }, [
    el("h2", { class: "stint-card__title" }, t("Overview")),
    el("div", { class: "sess__stats stint-summary__figures" }, figures.map((x) => stat(x.label, x.value, x.title))),
    reference,
    statements.length ? el("ul", { class: "stint-summary__points" }, statements.map((x) => el("li", {}, x))) : null,
  ]);
}

// The section bar: a link per group to its first section that is on the page. A click opens a
// folded section and scrolls to it (the address does not change).
export const NAV_GROUPS = () => [
  [t("Overview"), ["stint-summary"]],
  [t("Pace"), ["stint-pace"]],
  [t("Tyres"), ["stint-stints", "stint-tyres", "stint-wheels"]],
  [t("Fuel"), ["stint-fuel"]],
  [t("Strategy"), ["stint-pits", "stint-forecast", "stint-strategy"]],
  [t("Compare"), ["stint-compare", "stint-sessions", "stint-drivers"]],
  [t("Laps"), ["stint-sectors", "stint-laps"]],
];

export function navBar(root, onOpen) {
  const links = NAV_GROUPS().map(([label, ids]) => {
    const id = ids.find((x) => root.querySelector(`#${x}`));
    if (!id) return null;
    const a = el("a", { class: "stint-nav__link", href: `#${id}` }, label);
    a.addEventListener("click", (event) => {
      event.preventDefault();
      const target = root.querySelector(`#${id}`);
      if (!target) return;
      if (target.setOpen && target.classList.contains("stint-card--folded")) { target.setOpen(true); if (onOpen) onOpen(id); }
      if (target.scrollIntoView) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    return a;
  }).filter(Boolean);
  return el("nav", { class: "stint-nav", "aria-label": t("Sections") }, links);
}
