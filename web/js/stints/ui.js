// stints/ui.js — the building blocks every section of the Stint Analyzer uses (V1.0.3: split out of
// pages/stints.js): formatting, cards, tables, tags, the flag names, and the chart module, which is
// loaded with the first session that is opened (the session list needs no charts).

import { el, formatDate, formatLapTime } from "../core/format.js";
import { t } from "../core/i18n.js";
import { NEUTRAL, SERIES_COLORS } from "../core/chart_core.js";

let charts = null;
export async function loadCharts() {
  if (!charts) charts = await import("./chart.js");
  return charts;
}
// V1.1: on a phone only a few sections start open; a chart there is drawn when its section is (drawLazy).
export const phoneQuery = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(max-width: 700px)") : null);
export const onPhone = () => Boolean(phoneQuery()?.matches);
export const chart = (series, options = {}) => {
  if (!onPhone()) return charts.chart(series, options);
  const slot = el("div", { class: "stint-lazy" });
  slot.draw = () => slot.replaceWith(charts.chart(series, options));
  return slot;
};
export const drawLazy = (root) => { for (const slot of root.querySelectorAll(".stint-lazy")) slot.draw(); };
export const legend = (items) => charts.legend(items);
export const createGroup = () => charts.createChartGroup();

export const COLORS = SERIES_COLORS;
export const GREY = NEUTRAL;
export const fin = (v) => typeof v === "number" && Number.isFinite(v);
export const dash = "—";
export const f = (v, d = 2, unit = "") => (fin(v) ? `${v.toFixed(d)}${unit ? ` ${unit}` : ""}` : dash);
export const signed = (v, d = 3, unit = "s") => (fin(v) ? `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v).toFixed(d)}${unit ? ` ${unit}` : ""}` : dash);
export const lapTime = (v) => (fin(v) ? formatLapTime(v) : dash);
export const dateOf = (unix) => (unix ? formatDate(new Date(unix * 1000).toISOString()) : dash);
export const duration = (s) => (fin(s) ? `${Math.floor(s / 3600) ? `${Math.floor(s / 3600)} h ` : ""}${Math.floor((s % 3600) / 60)} min` : dash);

export const FLAG_LABELS = () => ({
  invalid: t("invalid"), not_counted: t("not counted"), outlap: t("out-lap"), inlap: t("in-lap"), pit_stop: t("pit stop"), traffic: t("traffic"),
  blue_flag: t("blue flag"), race_start: t("race start"), wet: t("wet"), damage: t("damage"),
  gap_before: t("laps missing before"), outlier: t("outlier"),
});
export const FLAG_HELP = () => ({
  invalid: t("The lap is not valid."),
  not_counted: t("Valid, but it does not count: in review, not scored or set aside."),
  outlap: t("Started in the pit lane (measured)."),
  inlap: t("Ended in the pit lane (measured)."),
  pit_stop: t("Stood still in the pit lane for at least 1 s (measured)."),
  traffic: t("At least 10 % of the lap less than 1 s behind another car (LMU's time gap)."),
  blue_flag: t("A blue flag was shown for at least 5 % of the lap."),
  race_start: t("First lap of a race."),
  wet: t("Wet or partly wet track (measured per wheel)."),
  damage: t("LMU reported more body damage than on the lap before."),
  outlier: t("Slower than the threshold relative to the median of the other clean laps."),
});
export const REASON_LABELS = () => ({
  session_start: t("session start"), pit: t("pit stop"), pit_counter: t("pit stop (LMU counter)"),
  tyres: t("new tyres (measured)"), refuel: t("refuelled (measured)"), compound: t("compound changed"),
  driver: t("driver change"), joined: t("recorded apart"),
});

// V1.2.1.1: the name of the driver of a lap in a race with several (data.drivers), null otherwise
export function driverNames(data) {
  return data.race && Array.isArray(data.drivers) ? Object.fromEntries(data.drivers.map((d) => [d.driver_id, d.name || "?"])) : null;
}

// extra: { id, class, collapsed, summary } — V1.0.5: `collapsed: true` asks the page to fold the
// section (it has nothing to say: no pit stop, no forecast …); `summary` is the short text shown
// next to the folded title. The page (pages/stints.js) decides, and remembers the user's choice.
export function card(title, children, extra = {}) {
  return el("section", {
    class: `card stint-card ${extra.class || ""}`, id: extra.id || null,
    "data-collapsed": extra.collapsed ? "true" : null, "data-summary": extra.summary || null,
  }, [el("h2", { class: "stint-card__title" }, title), ...[].concat(children).filter(Boolean)]);
}

// V1.0.5: fold a section: the title becomes a button, everything under it is hidden — never
// removed, one click opens it. onToggle(open) is told every change (the page remembers it).
export function makeCollapsible(section, collapsed, onToggle) {
  const title = section.querySelector(".stint-card__title");
  if (!title || [...section.children].some((c) => c.classList.contains("stint-card__body"))) return section;
  const body = el("div", { class: "stint-card__body", id: section.id ? `${section.id}-body` : null });
  while (title.nextSibling) body.appendChild(title.nextSibling);
  section.appendChild(body);
  const label = title.textContent;
  const summary = section.getAttribute("data-summary");
  const extra = el("span", { class: "stint-card__summary" }, summary ? ` · ${summary}` : "");
  const button = el("button", { type: "button", class: "stint-card__toggle", "aria-controls": body.id || null }, [
    el("span", { class: "stint-card__chevron", "aria-hidden": "true" }), label, extra]);
  title.textContent = "";
  title.appendChild(button);
  const set = (open) => {
    body.hidden = !open;
    button.setAttribute("aria-expanded", open ? "true" : "false");
    section.classList.toggle("stint-card--folded", !open);
    extra.hidden = open;
    if (open) drawLazy(body);
  };
  set(!collapsed);
  section.setOpen = (open) => { set(open); };
  button.addEventListener("click", () => {
    const open = body.hidden;
    set(open);
    if (onToggle) onToggle(open);
  });
  return section;
}
export function note(text, cls = "") { return el("p", { class: `subtitle stint-note ${cls}` }, text); }
export function estimateTag() { return el("span", { class: "stint-tag stint-tag--estimate", title: t("Calculated from measured values; not measured itself.") }, t("estimate")); }
export function measuredTag() { return el("span", { class: "stint-tag stint-tag--measured" }, t("measured")); }
export function stat(label, value, title, tag) {
  return el("div", { class: "sess__stat", title: title || null }, [
    el("div", { class: "sess__stat-label" }, [label, tag ? " " : null, tag || null]),
    el("div", { class: "sess__stat-value" }, value),
  ]);
}
export function table(head, rows, cls = "") {
  return el("div", { class: "stint-table-wrap" }, el("table", { class: `table stint-table ${cls}` }, [
    el("thead", {}, el("tr", {}, head.map((h) => el("th", { title: (h && h.title) || null }, (h && h.text) || h)))),
    el("tbody", {}, rows.map((r) => el("tr", { class: r.cls || null }, r.cells.map((c) => el("td", {}, c))))),
  ]));
}

// ------------------------------------------------------------------ query

export function stintColor(n) { return COLORS[(n - 1) % COLORS.length]; }

// " (0.021 … 0.068)" — the 95 % range of a slope
export function ciText(ci, digits = 3) {
  return ci && fin(ci[0]) && fin(ci[1]) ? ` (${ci[0].toFixed(digits)} … ${ci[1].toFixed(digits)})` : "";
}

// V1.0.5: a slope (s per lap) for a table cell or a figure: the number when its 95 % range lies on
// one side of 0, else "n.s." (not significant) with the number and its range in the tooltip; a dash
// without a fit. fit: { ok?, slope, ci, significant } (stats.js degradation / sessionTrend).
export function slopeText(fit, { digits = 3, unit = "s", perLap = false } = {}) {
  if (!fit || fit.ok === false || !fin(fit.slope)) return el("span", { class: "subtitle" }, dash);
  const value = perLap ? t("{0} s/lap", [signed(fit.slope, digits, "")]) : signed(fit.slope, digits, unit);
  const range = fit.ci ? t("95 % range: {0} to {1} s", [fit.ci[0].toFixed(digits), fit.ci[1].toFixed(digits)]) : "";
  if (fit.significant) return el("span", { title: range || null }, value);
  return nsTag(`${value}${range ? ` · ${range}` : ""}`);
}

// "n.s." — a slope whose 95 % range includes 0; `detail` (the number and its range) in the tooltip
export function nsTag(detail = "") {
  return el("span", { class: "stint-ns", title: `${t("Not significant: the 95 % range of the slope includes 0, so it is no trend yet.")}${detail ? ` ${detail}` : ""}` }, t("n.s."));
}

// x of a lap in the charts over the whole session: its position in the session (1, 2, …)
