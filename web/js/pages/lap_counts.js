// pages/lap_counts.js — V1.1: "Driven laps", your own uploaded laps per class, track and car. Only you see it.
//
//   lapCountsSection(driverId)  the section of your own driver page (empty on anybody else's)
//   lapCountsCard()             the short form for the dashboard, with a link to the section
//
// One request (GET /drivers/me/lap-counts); everything else is added up here. Both stay empty while there is
// nothing to show or the server does not know the request.

import { el } from "../core/format.js";
import { t, tp } from "../core/i18n.js";
import { classDot } from "../core/class_mark.js";
import { link } from "../core/link.js";
import { store } from "../core/state.js";
import { loadTrackNames, trackLabel } from "../core/tracks.js";
import { helpNote } from "../analysis/help.js";
import { myLapsApi } from "../core/my_laps_api.js";

export const FIGURES = ["valid", "invalid", "in_review", "not_scored"];
const figureLabel = (key) => ({ valid: t("Valid"), invalid: t("Invalid"), in_review: t("In review"), not_scored: t("Not scored") })[key];

export function addUp(rows) {
  const sum = { total: 0 };
  for (const key of FIGURES) {
    sum[key] = rows.reduce((n, r) => n + (r[key] || 0), 0);
    sum.total += sum[key];
  }
  return sum;
}

// [{ key, rows, total, valid, … }] per value of row[field], most laps first
export function groupCounts(rows, field) {
  const groups = new Map();
  for (const row of rows) {
    const key = row[field] || "";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return [...groups].map(([key, list]) => ({ key, rows: list, ...addUp(list) }))
    .sort((a, b) => b.total - a.total || String(a.key).localeCompare(String(b.key)));
}

// your laps on one track: the lap list of the LapTime Analyzer (?track= and ?validity=)
export function lapsHref(track, validity = "all") {
  return `${link.analysis()}?${new URLSearchParams({ track, validity })}`;
}

const className = (name) => (name ? classDot(name) : el("span", {}, t("Unknown class")));
const trackLink = (track) => el("a", { href: lapsHref(track), class: "lap-counts__track", title: t("Show these laps") }, `${trackLabel(track)} →`);

function figures(sum) {
  return [
    el("span", { class: "lap-counts__total", "data-figure": "total" }, String(sum.total)),
    el("span", { class: "lap-counts__figures" }, FIGURES.map((key) => el("span", { class: `lap-counts__figure${sum[key] ? "" : " lap-counts__figure--none"}`, "data-figure": key }, [
      el("span", { class: "lap-counts__n" }, String(sum[key])), " ", el("span", { class: "lap-counts__label" }, figureLabel(key)),
    ]))),
  ];
}

function line(name, sum, extra = "") {
  return el("div", { class: `lap-counts__line ${extra}`.trim() }, [el("span", { class: "lap-counts__name" }, name), ...figures(sum)]);
}

function classView(rows) {
  return groupCounts(rows, "car_class").map((cls) => el("details", { class: "lap-counts__group", "data-color": cls.key ? cls.key.toLowerCase().replace(/[^a-z0-9]+/g, "-") : "", "data-class": cls.key }, [
    el("summary", { class: "lap-counts__line lap-counts__line--class" }, [el("span", { class: "lap-counts__name" }, className(cls.key)), ...figures(cls)]),
    ...groupCounts(cls.rows, "track_name").map((track) => el("div", { class: "lap-counts__sub", "data-track": track.key }, [
      line(trackLink(track.key), track),
      ...groupCounts(track.rows, "car_model").map((car) => line(car.key, car, "lap-counts__line--car")),
    ])),
  ]));
}

function trackView(rows) {
  return groupCounts(rows, "track_name").map((track) => el("details", { class: "lap-counts__group", "data-track": track.key }, [
    el("summary", { class: "lap-counts__line lap-counts__line--class" }, [el("span", { class: "lap-counts__name" }, trackLink(track.key)), ...figures(track)]),
    ...track.rows.map((row) => el("div", { class: "lap-counts__sub" }, line(el("span", {}, [className(row.car_class), ` ${row.car_model}`]), addUp([row]), "lap-counts__line--car"))),
  ]));
}

async function load() {
  try {
    const [data] = await Promise.all([myLapsApi.lapCounts(), loadTrackNames()]);
    return data && Array.isArray(data.rows) ? data.rows : [];
  } catch {
    return [];
  }
}

export function lapCountsSection(driverId) {
  const host = el("section", { class: "lap-counts", id: "driven-laps" });
  const own = store.getSession()?.driverId;
  if (own == null || String(own) !== String(driverId)) return host;
  load().then((rows) => {
    if (!rows.length) return;
    const list = el("div", { class: "card lap-counts__list" });
    const modes = [["class", t("By class")], ["track", t("By track")]];
    const buttons = modes.map(([mode, label]) => el("button", { type: "button", class: "btn btn--ghost btn--sm", "data-mode": mode }, label));
    const show = (mode) => {
      for (const b of buttons) {
        b.classList.toggle("active", b.dataset.mode === mode);
        b.setAttribute("aria-pressed", b.dataset.mode === mode ? "true" : "false");
      }
      list.replaceChildren(...(mode === "track" ? trackView(rows) : classView(rows)), line(t("All laps"), addUp(rows), "lap-counts__line--sum"));
    };
    buttons.forEach((b) => b.addEventListener("click", () => show(b.dataset.mode)));
    host.append(
      el("div", { class: "lap-counts__head" }, [el("h2", {}, t("Driven laps")), el("div", { class: "lap-counts__switch" }, buttons)]),
      helpNote(t("Every lap you uploaded, counted like the figures above; only you see this list. Laps from before V1.1 may be missing: LMU gave no time for some laps, and older versions of the recorder did not upload those.")),
      list,
    );
    show("class");
    if (new URLSearchParams(window.location.search).get("section") === "laps") host.scrollIntoView?.({ block: "start" });
  });
  return host;
}

export function lapCountsCard() {
  const host = el("div", { class: "lap-counts-card" });
  const session = store.getSession();
  if (session?.driverId == null) return host;
  load().then((rows) => {
    if (!rows.length) return;
    const sum = addUp(rows);
    host.appendChild(el("div", { class: "card" }, [
      el("div", { class: "lap-counts__head" }, [
        el("strong", {}, `${t("Driven laps")}: ${tp("{0} lap", "{0} laps", sum.total, [sum.total])}`),
        el("a", { class: "small-link", href: `${link.driver(session.driverId, session.displayName)}?section=laps` }, t("All driven laps →")),
      ]),
      el("div", { class: "lap-counts__brief" }, groupCounts(rows, "car_class").map((cls) => el("span", { "data-class": cls.key }, [
        className(cls.key), " ", el("strong", {}, String(cls.total)),
      ]))),
    ]));
  });
  return host;
}
