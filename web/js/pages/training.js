// pages/training.js — V1.0.5 WP-G: the training history of one track + car model.
//
// Every session is a point (best lap, median, consistency, track temperature, best sectors); the
// goal is a line; the set-up note of each session sits in the table next to how much faster (or
// slower) the session was than the one before — "what took me from 1:32.8 to 1:31.6?". A click on a
// point opens the lap analysis of that session's best lap. One request: GET /training/history.
//
// Address: /training/<track>[/<car model>][?driver=<id>] (core/link.js link.training()).
import { loadError } from "../core/load_error.js";
import { ink } from "../core/theme.js";
import { el, formatLapTime } from "../core/format.js";
import { locale, t, tp } from "../core/i18n.js";
import { link } from "../core/link.js";
import { navigate, routeQuery } from "../core/router.js";
import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { chart, legend } from "../stints/chart.js";
import { SERIES_COLORS } from "../core/chart_core.js";
import { goalBox, formatGap } from "../core/goal.js";
import { sessionNoteBox, noteSummary } from "../core/session_note.js";
import { trainingApi } from "../core/training_api.js";
import { loadTrackNames, trackLabel } from "../core/tracks.js";

const SECTOR_COLORS = SERIES_COLORS.slice(0, 3);

export function sessionTypeLabel(type) {
  if (type >= 10 && type <= 13) return t("Race");
  if (type >= 5 && type <= 8) return t("Qualifying");
  return t("Practice");
}

export function dayLabel(epoch) {
  if (!Number.isFinite(epoch)) return "—";
  return new Date(epoch * 1000).toLocaleDateString(locale(), { year: "numeric", month: "short", day: "numeric" });
}

// V1.0.6 WP-4: the x axis shows the DAY of each session ("14 Dec"), not #1 … #5. Sessions stay evenly spaced
// (one point each, so two sessions of one day are two points); the 2nd, 3rd … session of a day gets " · 2", " · 3"
// so they can be told apart. The year (2 digits) joins in only where the sessions span more than one year.
// -> one label per session, in the order of `sessions`.
export function sessionAxisLabels(sessions) {
  const years = new Set(sessions.map((s) => (Number.isFinite(s.started) ? new Date(s.started * 1000).getFullYear() : null)));
  const withYear = years.size > 1;
  const seen = new Map();
  return sessions.map((s) => {
    if (!Number.isFinite(s.started)) return "";
    const day = new Date(s.started * 1000).toLocaleDateString(locale(), { day: "numeric", month: "short", ...(withYear ? { year: "2-digit" } : {}) });
    const n = (seen.get(day) || 0) + 1;
    seen.set(day, n);
    return n > 1 ? `${day} · ${n}` : day;
  });
}

const gapCell = (value) => {
  if (value === null || value === undefined) return el("td", {}, "—");
  return el("td", { class: value < 0 ? "training-better" : value > 0 ? "training-worse" : "" }, formatGap(value));
};

/** The charts' series from the history (pure: the test draws them without a server). */
export function chartSeries(sessions, onOpen) {
  const at = (i) => i + 1;
  const meta = (s, extra = {}) => ({ title: `${dayLabel(s.started)} · ${sessionTypeLabel(s.session_type)}`, ...extra });
  const best = [], median = [], spread = [], temp = [];
  const sectors = [[], [], []];
  const floor = [null, null, null];
  for (const s of sessions) (s.sectors || []).forEach((v, i) => { if (v !== null && (floor[i] === null || v < floor[i])) floor[i] = v; });
  sessions.forEach((s, i) => {
    if (s.best !== null) {
      const note = noteSummary(s.note);
      best.push([at(i), s.best, meta(s, { lap: s.best_lap_id, label: note ? `${t("Set-up")}: ${note}` : undefined, radius: s.personal_best ? 5 : 3.5 })]);
    }
    if (s.median !== null) median.push([at(i), s.median, meta(s)]);
    if (s.consistency) spread.push([at(i), s.consistency.spread, meta(s)]);
    if (s.track_temp !== null) temp.push([at(i), s.track_temp, meta(s)]);
    (s.sectors || []).forEach((v, k) => { if (v !== null) sectors[k].push([at(i), Math.round((v - floor[k]) * 1000) / 1000, meta(s)]); });
  });
  return { best, median, spread, temp, sectors };
}

function charts(history, group) {
  const sessions = history.sessions;
  const s = chartSeries(sessions);
  // only real sessions get a label (with one session the axis also spans 0 and 2)
  const labels = sessionAxisLabels(sessions);
  const xFormat = (x) => (Math.round(x) >= 1 && Math.round(x) <= sessions.length ? labels[Math.round(x) - 1] : "");
  const tooltipTitle = (x) => {
    const row = sessions[Math.round(x) - 1];
    return row ? `#${Math.round(x)} · ${dayLabel(row.started)} · ${sessionTypeLabel(row.session_type)}` : "";
  };
  const common = { legend: true, group, integerX: true, xFormat, tooltipTitle, xLabel: t("Date of the session (oldest first)") };
  const openBest = (m) => { if (m && m.lap) navigate(link.analysis({ a: m.lap })); };
  const goal = history.goal && history.goal.target_time ? [{ y: history.goal.target_time, label: t("Goal"), color: ink("#4CA771"), dashed: true }] : [];
  const out = [];
  out.push(el("h2", {}, t("Best lap and median per session")));
  out.push(chart([
    { label: t("Best lap"), color: SERIES_COLORS[0], kind: "line", points: s.best, width: 1.2, legend: false, tooltip: false },
    { label: t("Best lap"), color: SERIES_COLORS[0], kind: "dots", points: s.best, onClick: openBest, format: formatLapTime },
    { label: t("Median (pace laps)"), color: SERIES_COLORS[1], kind: "line", points: s.median, format: formatLapTime },
  ], { ...common, height: 260, yFormat: formatLapTime, yLabel: t("Lap time"), hlines: goal, invertY: false }));
  out.push(el("p", { class: "subtitle" }, t("Click a point to open the lap analysis of that session's best lap.")));
  if (s.sectors.some((k) => k.length)) {
    out.push(el("h2", {}, t("Sectors: best of each session, gap to your best")));
    out.push(chart(s.sectors.map((points, k) => ({ label: `S${k + 1}`, color: SECTOR_COLORS[k], kind: "line", points, format: (v) => formatGap(v) })),
      { ...common, height: 200, yFormat: (v) => `${v.toFixed(2)} s`, yLabel: t("Gap to best sector"), yMin: 0 }));
  }
  if (s.spread.length) {
    out.push(el("h2", {}, t("Consistency and track temperature")));
    out.push(chart([{ label: t("Spread of pace laps"), color: SERIES_COLORS[3], kind: "dots", points: s.spread, format: (v) => `${v.toFixed(2)} s` }],
      { ...common, height: 160, yFormat: (v) => `${v.toFixed(2)} s`, yLabel: t("Spread (lower is steadier)"), yMin: 0 }));
    out.push(el("p", { class: "subtitle" }, t("Robust spread of the pace laps; from 5 laps on the trend is taken out. Sessions with fewer than 3 pace laps have no value.")));
  }
  if (s.temp.length) {
    out.push(chart([{ label: t("Track temperature"), color: SERIES_COLORS[2], kind: "line", points: s.temp, format: (v) => `${v.toFixed(1)} °C` }],
      { ...common, height: 140, yFormat: (v) => `${v.toFixed(0)} °C`, yLabel: t("Track temperature") }));
  }
  return out;
}

function table(history, own) {
  const rows = [...history.sessions].map((s, i) => ({ s, n: i + 1 })).reverse();
  const head = el("tr", {}, [t("No."), t("Date"), t("Type"), t("Laps"), t("Best"), t("vs. previous session"), t("Median"), t("Consistency"), t("Track"), t("Set-up")]
    .map((h) => el("th", {}, h)));
  const body = rows.map(({ s, n }) => el("tr", {}, [
    el("td", {}, String(n)),
    el("td", {}, dayLabel(s.started)),
    el("td", {}, sessionTypeLabel(s.session_type)),
    el("td", {}, String(s.laps)),
    el("td", {}, s.best_lap_id
      ? el("a", { class: "lap-time", href: link.analysis({ a: s.best_lap_id }) }, formatLapTime(s.best))
      : "—"),
    gapCell(s.improvement ? s.improvement.best : null),
    el("td", { class: "lap-time" }, s.median !== null ? formatLapTime(s.median) : "—"),
    el("td", {}, s.consistency ? `${s.consistency.spread.toFixed(2)} s` : "—"),
    el("td", {}, s.track_temp !== null ? `${s.track_temp.toFixed(0)} °C` : "—"),
    el("td", {}, [
      sessionNoteBox({ lapId: s.key_lap_id, note: s.note, editable: own, onChange: (note) => { s.note = note; } }),
      el("a", { class: "subtitle", href: link.stints({ lap: s.key_lap_id, driver: own ? undefined : history.driver.id }) }, t("Open session")),
    ]),
  ]));
  return el("div", { class: "table-scroll" }, el("table", { class: "training-table" }, [el("thead", {}, head), el("tbody", {}, body)]));
}

// V1.0.6 WP-4: the track + car combinations of the driver (most recently driven first) as a choice — shown on
// every own history page, so the page is no dead end without a track in the address
export function comboPicker(combos, history) {
  if (!Array.isArray(combos) || combos.length < 2) return null;
  const key = (c) => `${c.track_name}\u0000${c.car_model}`;
  const select = el("select", { class: "input", id: "trainingCombo", "aria-label": t("Track and car") }, combos.map((c) =>
    el("option", { value: key(c), ...(history && c.track_name === history.track_name && c.car_model === history.car_model ? { selected: "" } : {}) },
      `${trackLabel(c.track_name, c.track_display)} · ${c.car_model || c.car_name} (${c.laps})`)));
  select.addEventListener("change", () => {
    const c = combos.find((x) => key(x) === select.value);
    if (c) navigate(link.training({ track: c.track_name, car: c.car_model }));
  });
  return el("div", { class: "training-pick" }, [el("label", { for: "trainingCombo" }, t("Track and car")), select]);
}

export function drawHistory(container, history, combos = null) {
  container.innerHTML = "";
  const own = history.driver.own;
  const title = `${trackLabel(history.track_name)}${history.car_model ? ` · ${history.car_model}` : ""}`;
  container.appendChild(el("h1", {}, t("Training history")));
  container.appendChild(el("p", { class: "subtitle" }, `${title}${own ? "" : ` · ${history.driver.name || ""}`}`));
  const picker = history.driver.own ? comboPicker(combos, history) : null;
  if (picker) container.appendChild(picker);
  else if (history.car_models.length > 1) {
    const select = el("select", { class: "input", id: "trainingCar", "aria-label": t("Car") }, history.car_models.map((c) =>
      el("option", { value: c.car_model, ...(c.car_model === history.car_model ? { selected: "" } : {}) }, `${c.car_model} (${tp("{0} lap", "{0} laps", c.laps)})`)));
    select.addEventListener("change", () => navigate(link.training({ track: history.track_name, car: select.value, driver: own ? undefined : history.driver.id })));
    container.appendChild(el("div", { class: "training-pick" }, [el("label", { for: "trainingCar" }, t("Car")), select]));
  }
  if (!history.sessions.length) {
    container.appendChild(el("div", { class: "empty-state" }, t("No sessions on this track and car yet.")));
    return;
  }
  const sum = history.summary;
  container.appendChild(el("p", {}, [
    el("span", { class: "tag" }, tp("{0} session", "{0} sessions", sum.sessions)),
    " ", el("span", { class: "tag" }, tp("{0} lap", "{0} laps", sum.laps)),
    " ", el("span", { class: "tag" }, `${t("Best")} ${formatLapTime(sum.best)}`),
    sum.ideal ? el("span", { class: "tag", title: t("Sum of your best sectors: calculated, not a lap you drove.") }, ` ${t("Best sectors")} ${formatLapTime(sum.ideal)}`) : null,
    history.valid_laps_only ? el("span", { class: "tag" }, t("valid laps only")) : null,
  ]));
  if (own) {
    container.appendChild(el("div", { class: "card" }, goalBox({
      trackName: history.track_name, carModel: history.car_model, goal: history.goal, best: sum.best, editable: true,
      onChange: () => load(container, history.track_name, history.car_model, null, combos),
    })));
  }
  const grid = el("div", { class: "training-grid" });
  charts(history, null).forEach((node) => grid.appendChild(node));
  container.appendChild(grid);
  container.appendChild(el("h2", {}, t("What changed between the sessions")));
  container.appendChild(table(history, own));
  container.appendChild(legend([{ label: t("Faster than the session before"), color: ink("#4CA771") }, { label: t("Slower"), color: SERIES_COLORS[0] }]));
}

// the driver's own combinations (the choice at the top); a failure only leaves the choice away
async function ownCombos(driverId) {
  const id = driverId ? null : (store.getSession() || {}).driverId;
  if (!id) return null;
  try {
    const data = await api.driverProgress(id);
    return data && Array.isArray(data.combos) ? data : null;
  } catch {
    return null;
  }
}

// `combos`: the choice's data or a promise of it (started alongside, so the page needs no chain of requests)
async function load(container, trackName, carModel, driverId, combosOrPromise) {
  let history;
  let combos;
  try {
    [history, , combos] = await Promise.all([trainingApi.history({ trackName, carModel, driverId }), loadTrackNames().catch(() => null), combosOrPromise]);
  } catch (err) {
    container.innerHTML = "";
    container.appendChild(loadError(err));
    return;
  }
  drawHistory(container, history, combos);
}

export async function renderTraining(container) {
  container.classList.add("panel--wide");
  const q = routeQuery();
  const track = q.get("track");
  const car = q.get("car");
  const driver = q.get("driver") || null;
  container.appendChild(el("div", { class: "notice page-loading" }, t("Loading …")));
  const data = ownCombos(driver).then((d) => (d ? d.combos : null));
  if (track) {
    await load(container, track, car, driver, data);
    return;
  }
  // V1.0.6 WP-4: the menu link has no track: the combination driven last (the first of the list), else an explanation
  const combos = await data;
  const last = combos && combos[0];
  if (!last) {
    container.innerHTML = "";
    container.appendChild(el("h1", {}, t("Training history")));
    container.appendChild(el("div", { class: "empty-state" }, [
      t("No training history yet: a track and car need at least 2 valid laps. Drive a few laps, or pick a track on the circuits page. "),
      el("a", { href: "/circuits" }, t("Circuits")),
    ]));
    return;
  }
  await load(container, last.track_name, last.car_model, driver, combos);
}
