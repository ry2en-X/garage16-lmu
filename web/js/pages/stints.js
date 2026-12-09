// pages/stints.js — the Stint Analyzer: a dashboard of its own, separate from the
// LapTime Analyzer (#/analysis). One driving session at a time: pace and consistency, stints,
// tyres and degradation, fuel and energy, vehicle state, traffic, pit stops, a forecast, the
// strategy calculator, and comparisons (stints, team mates).
//
//   #/stints                      your sessions (or a team mate's: ?driver=ID)
//   #/stints?lap=ID               the session this lap belongs to
//   #/sessions                    the V0.9.3 address — opens the same page
//
// Data: server/api/v1/stints.py (from the database only — fast). The statistics run here
// (web/js/stints/stats.js) so every filter applies at once. Every estimate is labelled as one;
// a figure that needs more data than there is says so instead of guessing.

import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { el } from "../core/format.js";
import { renderSignInPrompt } from "./auth.js";
import { sessionCard } from "./sessions.js";
import { t, tp } from "../core/i18n.js";
import { loadTrackNames, trackLabel } from "../core/tracks.js";
import * as S from "../stints/stats.js";
import { link } from "../core/link.js";
import { navigate, routeQuery } from "../core/router.js";
import { FLAG_HELP, FLAG_LABELS, createGroup, dash, dateOf, loadCharts, makeCollapsible, note, slopeText } from "../stints/ui.js";
import { navBar, summaryCard } from "../stints/section_summary.js";
import { sessionNoteBox } from "../core/session_note.js";

// ------------------------------------------------------------------ query

// the page's parameters (core/routes.js turns /stints/lap/123 and /stints/<track>/<day> into ?lap=)
export function parseStintQuery(input) {
  const p = input === undefined ? routeQuery()
    : typeof input === "string" ? new URLSearchParams(input.split("?")[1] || "") : input;   // a string: an old #/ address
  const num = (k) => (/^\d+$/.test(p.get(k) || "") ? Number(p.get(k)) : null);
  return { lap: num("lap"), driver: num("driver"), compareLap: num("compare") };
}

// ------------------------------------------------------------------ page

export async function renderStints(container) {
  loadTrackNames(); // Readable track names (tracks.js) — not awaited, never blocks the page
  container.classList.add("panel--wide");
  container.appendChild(el("h1", {}, t("Stint Analyzer")));
  container.appendChild(el("p", { class: "subtitle" }, t("Whole sessions: pace over the stint, tyres, fuel and energy, pit stops, traffic, forecasts and strategy. For a single lap use the LapTime Analyzer.")));
  if (!store.isSignedIn()) {
    renderSignInPrompt(container, t("Sign in to see your sessions."));
    return;
  }
  const q = parseStintQuery();
  if (q.lap) await renderSession(container, q.lap, q.compareLap);
  else await renderSessionList(container, q.driver);
}

async function renderSessionList(container, driverId) {
  const status = el("div", { class: "notice" }, t("Loading …"));
  container.appendChild(status);
  let data;
  try {
    data = await api.stintSessions({ driverId, limit: 20 });
  } catch (err) {
    status.className = "notice notice--error";
    status.textContent = err.message;
    return;
  }
  status.remove();
  if ((data.drivers || []).length > 1) {
    const select = el("select", { class: "input", "aria-label": t("Driver") }, data.drivers.map((d) => el("option", {
      value: d.id, ...(d.id === data.driver_id ? { selected: "selected" } : {}),
    }, d.own ? t("{0} (you)", [d.name]) : d.name)));
    select.addEventListener("change", () => { navigate(link.stints({ driver: select.value })); });
    container.appendChild(el("div", { class: "stint-toolbar" }, [el("label", {}, [t("Driver"), " ", select])]));
  }
  if (!data.own) container.appendChild(note(t("A team mate's sessions show their valid laps only.")));
  if (!data.sessions.length) {
    container.appendChild(el("div", { class: "empty-state" }, t("No laps uploaded yet — drive a few laps with the Garage16 client.")));
    return;
  }
  // A session's address is its track and day (/stints/fuji-speedway/2026-11-14), with -2,
  // -3 … for a second or third session on the same track that day (counted from the morning)
  const sessionLink = (session) => {
    const day = String(session.started || "").slice(0, 10);
    if (!session.track_name || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return link.stints({ lap: session.key_lap_id });
    const sameDay = data.sessions.filter((x) => x.track_name === session.track_name && String(x.started || "").slice(0, 10) === day).reverse();
    return link.stints({ track: session.track_name, date: day, n: sameDay.indexOf(session) + 1, driver: data.own ? null : data.driver_id });
  };
  for (const session of data.sessions) {
    const c = sessionCard(session);
    sessionTrendStat(c, session);
    const open = el("a", { class: "btn", href: sessionLink(session) }, t("Open in the Stint Analyzer"));
    c.insertBefore(el("div", { class: "stint-open" }, open), c.children[1] || null);
    container.appendChild(c);
  }
  if (data.total > data.sessions.length) {
    container.appendChild(note(t("Showing your {0} most recent sessions of {1}.", [data.sessions.length, data.total])));
  }
}

// V1.0.5: the "Trend" of a session card by the rule of the session page (server: /stints/sessions
// "trend" — without the warm-up laps, "n.s." when its 95 % range includes 0). The card itself comes
// from pages/sessions.js; only its Trend value is replaced. Without a "trend" (old server) it stays.
export function sessionTrendStat(cardNode, session) {
  if (!("trend" in session)) return;
  const statNode = [...cardNode.querySelectorAll(".sess__stat")].find((n) => {
    const label = n.querySelector(".sess__stat-label");
    return label && label.textContent === t("Trend");
  });
  const value = statNode && statNode.querySelector(".sess__stat-value");
  if (!value) return;
  const tr = session.trend;
  value.textContent = "";
  if (!tr) value.appendChild(el("span", { class: "subtitle", title: t("At least {0} clean laps after the warm-up laps needed.", [S.MIN_DEGRADATION_LAPS]) }, dash));
  else value.appendChild(slopeText({ slope: tr.per_lap, ci: tr.ci, significant: tr.significant }, { perLap: true }));
  statNode.title = t("Theil–Sen slope of the clean lap times over the session, without the first two laps on each tyre set (warm-up): + = getting slower. In brackets: the 95 % range of the slope; n.s. = the range includes 0, no trend.");
}

// ------------------------------------------------------------------ one session

export const SESSION_INCLUDE = "rule_sets,compare,team,note";

const DEFAULT_STATE = () => ({ exclude: [...S.NOT_CLEAN_DEFAULT], outlierPct: S.DEFAULT_OUTLIER_PCT, window: 5, stint: null,
  paceMode: "time", wheelValue: "temp", wearLimit: 50, fuelMargin: 1, compare: null, open: {} });

async function renderSession(container, lapId, compareLap) {
  const status = el("div", { class: "notice" }, t("Loading …"));
  container.appendChild(status);
  let data;
  try {
    // V1.0.5 (A4): rule sets, the session list for the comparison and the team comparison come
    // with the session — one request instead of five
    const [session] = await Promise.all([api.stintSession(lapId, { include: SESSION_INCLUDE }), loadCharts()]);
    data = session;
  } catch (err) {
    status.className = "notice notice--error";
    status.textContent = err.message;
    return;
  }
  status.remove();
  const back = el("a", { class: "btn btn--ghost", href: data.driver.own ? "/stints" : link.stints({ driver: data.driver.id }) }, t("← All sessions"));
  container.appendChild(el("div", { class: "stint-head" }, [
    back,
    el("div", {}, [
      el("h2", { class: "stint-head__title" }, `${trackLabel(data.track_name)} · ${data.car_model || dash}`),
      el("div", { class: "subtitle" }, [
        `${data.driver.name || ""} · ${dateOf(data.started)} – ${dateOf(data.ended)} · ${tp("{0} lap", "{0} laps", data.laps.length)}`,
        // V1.0.5 (C6): every session of this track and car over time
        data.car_model ? " · " : null,
        data.car_model ? el("a", { href: link.training({ track: data.track_name, car: data.car_model, driver: data.driver.own ? undefined : data.driver.id }) }, t("History")) : null,
      ]),
      // V1.0.5 (C1): the set-up diary note of this session (editable for your own sessions)
      data.laps.length ? sessionNoteBox({ lapId: data.laps[0].id, note: data.session_note ?? null, editable: !!data.driver.own }) : null,
    ]),
  ]));
  if (data.partial) container.appendChild(note(t("Another driver's session: only their valid laps are shown, so stints and pit stops may be incomplete."), "notice"));
  const s = data.summary || {};
  const missing = [];
  if (!s.has_pit_data) missing.push(t("pit lane"));
  if (!s.has_context) missing.push(t("pit stop counter, compound, damage"));
  if (!s.has_traffic) missing.push(t("gaps to other cars"));
  if (missing.length) {
    container.appendChild(note(t("Not recorded for these laps (client older than 0.9.4): {0}. Stints are then split where new tyres or fuel were measured.", [missing.join(", ")])));
  }

  const state = DEFAULT_STATE();
  // One cursor and one zoom window for every chart over "lap in session" (V1.0.3); it outlives a
  // re-render, so changing a filter keeps the zoomed laps.
  const group = createGroup();
  // V1.0.5 (B1): the head (figures + statements) and the section bar above the filters
  const summary = el("div", { class: "stint-summary-slot" });
  const nav = el("div", { class: "stint-nav-slot" });
  const body = el("div", { class: "stint-body" });
  const filters = el("div", { class: "stint-filters card" });
  container.append(summary, nav, filters, body);
  const remember = (id, open) => { state.open[id] = open; };
  const rerender = () => {
    filters.innerHTML = "";
    filterBar(filters, data, state, rerender);
    // the charts leave the shared group before they are thrown away (stints/chart.js dispose)
    for (const node of body.querySelectorAll(".schart")) if (node.dispose) node.dispose();
    body.innerHTML = "";
    const clean = S.cleanIds(data.laps, { exclude: state.exclude, outlierPct: state.outlierPct });
    summary.innerHTML = "";
    try {
      summary.appendChild(summaryCard(data, clean, state));
    } catch (err) {
      summary.appendChild(el("div", { class: "notice notice--error" }, `${t("This section could not be shown")}: ${err.message}`));
    }
    if (compareLap && !state.compare) state.compare = { lap: compareLap, driver: null, data: null };
    const ctx = { data, state, clean, rerender, compareLap, group, remember };
    for (const section of SECTIONS) {
      try {
        const node = section(ctx);
        if (!node) continue;
        body.appendChild(node);
        if (node.id) makeCollapsible(node, !isOpen(node, data, state), (open) => remember(node.id, open));
      } catch (err) {
        body.appendChild(el("div", { class: "notice notice--error" }, `${t("This section could not be shown")}: ${err.message}`));
      }
    }
    nav.innerHTML = "";
    nav.appendChild(navBar(container, (id) => remember(id, true)));
  };
  rerender();
}

// ------------------------------------------------------------------ folding (V1.0.5, F5/E5)

// LMU's session types: 10–13 race; 1–4 practice, 5–8 qualifying (0 test day, 9 warm-up).
export const isRace = (type) => Number.isInteger(type) && type >= 10 && type <= 13;
// what only matters in a race: folded in practice and qualifying (one click opens it)
export const RACE_ONLY = ["stint-pits", "stint-forecast", "stint-strategy"];

// Open or folded: what the user chose for this section last (kept over filter changes), else folded
// when the section says it has nothing to say (data-collapsed) or only matters in a race.
export function isOpen(node, data, state) {
  if (node.id in state.open) return state.open[node.id];
  if (node.getAttribute("data-collapsed") === "true") return false;
  return !(Number.isInteger(data.session_type) && !isRace(data.session_type) && RACE_ONLY.includes(node.id));
}

function filterBar(box, data, state, rerender) {
  const labels = FLAG_LABELS();
  const help = FLAG_HELP();
  const present = new Set(data.laps.flatMap((l) => l.flags));
  box.appendChild(el("strong", {}, t("Clean laps — leave out:")));
  const flags = el("div", { class: "stint-filters__flags" });
  for (const flag of S.SWITCHABLE_FLAGS) {
    const count = data.laps.filter((l) => l.flags.includes(flag)).length;
    const input = el("input", { type: "checkbox", ...(state.exclude.includes(flag) ? { checked: "checked" } : {}) });
    input.addEventListener("change", () => {
      state.exclude = input.checked ? [...state.exclude, flag] : state.exclude.filter((x) => x !== flag);
      rerender();
    });
    flags.appendChild(el("label", { class: `stint-filter${present.has(flag) ? "" : " stint-filter--none"}`, title: help[flag] || null }, [input, ` ${labels[flag]} (${count})`]));
  }
  const outlier = el("input", { type: "checkbox", ...(state.exclude.includes("outlier") ? { checked: "checked" } : {}) });
  outlier.addEventListener("change", () => {
    state.exclude = outlier.checked ? [...state.exclude, "outlier"] : state.exclude.filter((x) => x !== "outlier");
    rerender();
  });
  const pct = el("input", { type: "number", class: "input stint-filter__pct", min: "101", max: "130", step: "1", value: String(state.outlierPct), "aria-label": t("Outlier threshold in percent") });
  pct.addEventListener("change", () => {
    const v = Number(pct.value);
    if (v >= 101 && v <= 130) { state.outlierPct = v; rerender(); }
  });
  flags.appendChild(el("label", { class: "stint-filter", title: help.outlier }, [outlier, ` ${t("slower than")} `, pct, " % ", t("of the median")]));
  box.appendChild(flags);
  const win = el("select", { class: "input", "aria-label": t("Rolling average") }, [3, 5, 10].map((n) => el("option", { value: n, ...(n === state.window ? { selected: "selected" } : {}) }, tp("{0} lap", "{0} laps", n))));
  win.addEventListener("change", () => { state.window = Number(win.value); rerender(); });
  const reset = el("button", { type: "button", class: "btn btn--ghost" }, t("Reset filters"));
  reset.addEventListener("click", () => { Object.assign(state, DEFAULT_STATE(), { compare: state.compare, open: state.open }); rerender(); });
  box.appendChild(note(t("Charts: point at a lap to see every value of it in all charts, drag across a range to zoom (double-click: back), click a legend entry to hide it."), "stint-hint"));
  box.appendChild(el("div", { class: "stint-filters__row" }, [el("label", {}, [t("Rolling average over"), " ", win]), reset]));
}

// ------------------------------------------------------------------ sections

import { compareSection, driversSection, lapsSection, sectorsSection } from "../stints/section_compare.js";
import { fuelSection, pitSection, stateSection, trafficSection } from "../stints/section_fuel.js";
import { paceSection } from "../stints/section_pace.js";
import { forecastSection, strategySection } from "../stints/section_plan.js";
import { sessionsSection } from "../stints/section_sessions.js";
import { stintsSection, tyresSection, wheelsSection } from "../stints/section_tyres.js";

const SECTIONS = [paceSection, stintsSection, tyresSection, wheelsSection, fuelSection, stateSection, trafficSection, pitSection, forecastSection, strategySection, compareSection, sessionsSection, sectorsSection, driversSection, lapsSection];

