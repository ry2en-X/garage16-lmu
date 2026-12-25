// pages/dashboard_sessions.js — V1.0.5 WP-F: "My Sessions" and the session report on the dashboard.
//
//   * the session report: how the newest session went (best lap against your personal best of this
//     track and car, median, spread, the sector that came closest), with links to the Stint
//     Analyzer and the best lap, and a button that posts it to the team's Discord channel
//     (only when you are in a team with a connected channel; only when you press it)
//   * "My Sessions": one row per session (the same sessions as the Stint Analyzer), opening to its
//     laps — the laps come with the answer, no second request. "More sessions" pages on.
//
// Everything comes from GET /api/v1/dashboard/sessions (server/api/v1/dashboard.py); sector times can
// be missing (null) and are then left out, never invented.

import { api } from "../core/api.js";
import { el, formatLapTime } from "../core/format.js";
import { getLanguage, locale, t, tp } from "../core/i18n.js";
import { link } from "../core/link.js";
import { trackLabel } from "../core/tracks.js";
import { lapMark, lapTimeNode, validityParam } from "../core/lap_mark.js";

const KIND_LABEL = () => ({ practice: t("Practice"), qualifying: t("Qualifying"), race: t("Race"), other: t("Session") });

// "4.11." (German) / "Nov 4" (English); with the year when it is not this year
export function shortDate(epochSeconds) {
  if (epochSeconds == null) return "—";
  const d = new Date(epochSeconds * 1000);
  if (Number.isNaN(d.getTime())) return "—";
  const german = getLanguage() === "de";
  const thisYear = d.getFullYear() === new Date().getFullYear();
  if (german) {
    const base = `${d.getDate()}.${d.getMonth() + 1}.`;
    return thisYear ? base : `${base}${d.getFullYear()}`;
  }
  const base = d.toLocaleDateString("en", { month: "short", day: "numeric" });
  return thisYear ? base : `${base}, ${d.getFullYear()}`;
}

function shortTime(epochSeconds) {
  if (epochSeconds == null) return "";
  return new Date(epochSeconds * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
}

const seconds = (value) => `${Math.abs(value).toFixed(3)} s`;
const signed = (value) => `${value > 0 ? "+" : value < 0 ? "−" : "±"}${Math.abs(value).toFixed(3)}`;
const spread = (stdev) => (stdev == null ? "—" : `±${stdev.toFixed(2)} s`);

// ---------------------------------------------------------------- session report

export function renderSessionReport(host, report, share) {
  host.innerHTML = "";
  if (!report) return;
  const stat = (label, value, hint) => el("div", { class: "report__stat", title: hint || null }, [
    el("span", { class: "report__label" }, label), el("strong", {}, value)]);

  let bestNote = null;
  if (report.best == null) bestNote = el("span", { class: "tag tag--invalid" }, t("no valid lap"));
  else if (report.first_time) bestNote = el("span", { class: "tag tag--basic" }, t("first laps on this track and car"));
  else if (report.new_pb) bestNote = el("span", { class: "tag tag--valid", "data-report": "pb" }, t("New personal best: {0} faster", [seconds(report.improvement)]));
  else bestNote = el("span", { class: "report__gap", "data-report": "gap" }, t("{0} to your personal best", [signed(report.gap_to_pb)]));

  const strongest = report.strongest_sector;
  const stats = [
    stat(t("Laps"), tp("{0} lap", "{0} laps", report.lap_count, [report.lap_count])),
    stat(t("Best"), el("span", {}, [el("span", { class: "lap-time" }, formatLapTime(report.best)), " ", bestNote])),
    stat(t("Median"), formatLapTime(report.median)),
    stat(t("Consistency"), spread(report.stdev), t("Spread (standard deviation) of the clean laps — smaller is more consistent.")),
  ];
  if (strongest) {
    stats.push(stat(t("Closest sector"), t("Sector {0} ({1})", [strongest.sector, signed(strongest.delta)]),
      t("The sector in which this session came closest to (or beat) your best sector time before it.")));
  }

  const actions = el("div", { class: "report__actions" }, [
    el("a", { class: "small-link", href: link.stints({ lap: report.key_lap_id }) }, t("Stint analysis →")),
    report.best_lap_id ? el("a", { class: "small-link", href: link.analysis({ a: report.best_lap_id }) }, t("Analyse best lap →")) : null,
  ]);
  const notice = el("div", { class: "report__share-note subtitle" });
  const teams = (share && share.teams) || [];
  const sharedIds = new Set((share && share.shared) || []);
  if (teams.length && report.best != null) {
    if (teams.every((team) => sharedIds.has(team.id))) {
      actions.appendChild(el("span", { class: "tag tag--valid", "data-report": "shared" }, t("Shared in the team Discord")));
    } else {
      const button = el("button", { type: "button", class: "btn btn--ghost", "data-report": "share" }, t("Share in team Discord"));
      button.addEventListener("click", async () => {
        button.disabled = true;
        notice.textContent = "";
        try {
          await api.shareSessionReport(report.key_lap_id);
          button.replaceWith(el("span", { class: "tag tag--valid", "data-report": "shared" }, t("Shared in the team Discord")));
        } catch (err) {
          button.disabled = false;
          notice.textContent = err.message;
        }
      });
      actions.appendChild(button);
    }
  }

  host.appendChild(el("section", { class: "card report" }, [
    el("div", { class: "report__head" }, [
      el("h2", {}, t("Last session")),
      el("span", { class: "subtitle" }, [
        `${trackLabel(report.track_name)} · ${report.car_model} · ${KIND_LABEL()[report.kind] || ""} · ${shortDate(report.started)}`,
      ]),
    ]),
    el("div", { class: "report__stats" }, stats),
    actions,
    notice,
  ]));
}

// ---------------------------------------------------------------- My Sessions

function sessionRow(s) {
  const lapRows = s.laps.map((lap) => el("tr", {}, [
    el("td", {}, `#${lap.n}`),
    el("td", {}, lapTimeNode(lap, lap.t, lap.id === s.best_lap_id ? "lap-time--best" : "")),
    el("td", {}, lapMark(lap) || el("span", { class: "tag tag--valid" }, t("valid"))),
    el("td", {}, el("a", { href: link.analysis({ a: lap.id }) }, t("Analyse"))),
  ]));
  const summary = el("summary", { class: "session__summary" }, [
    el("div", { class: "session__what" }, [
      el("strong", {}, trackLabel(s.track_name)),
      el("span", { class: "session__car", title: s.car_model }, s.car_model),
      el("span", { class: "session__when" }, `${shortDate(s.started)} ${shortTime(s.started)}`.trim()),
      el("span", { class: "tag tag--basic" }, KIND_LABEL()[s.kind] || ""),
    ]),
    el("div", { class: "session__figures" }, [
      el("span", { class: "session__fig", "data-col": "laps" }, [el("small", {}, t("Laps")), String(s.lap_count)]),
      el("span", { class: "session__fig", "data-col": "best" }, [el("small", {}, t("Best")), el("span", { class: "lap-time" }, formatLapTime(s.best))]),
      el("span", { class: "session__fig", "data-col": "median" }, [el("small", {}, t("Median")), formatLapTime(s.median)]),
      el("span", { class: "session__fig", "data-col": "spread" }, [el("small", {}, t("Consistency")), spread(s.stdev)]),
    ]),
    el("div", { class: "session__links" }, [
      el("a", { class: "small-link", href: link.stints({ lap: s.key_lap_id }) }, t("Stint analysis")),
      s.best_lap_id ? el("a", { class: "small-link", href: link.analysis({ a: s.best_lap_id }) }, t("Lap analysis")) : null,
      // V1.0.5 (C6): this track and car over all sessions
      s.car_model ? el("a", { class: "small-link", href: link.training({ track: s.track_name, car: s.car_model }) }, t("History")) : null,
    ]),
  ]);
  const details = el("details", { class: "session" }, [
    summary,
    el("div", { class: "table-scroll" }, el("table", { class: "timing-table session__laps" }, [
      el("thead", {}, el("tr", {}, [t("Lap"), t("Time"), "", ""].map((h) => el("th", {}, h)))),
      el("tbody", {}, lapRows),
    ])),
  ]);
  return details;
}

// host: where the list goes; first: the answer of the first page ({ sessions, total });
// validity (V1.1): the filter `first` was asked with, kept for the further pages
export function renderSessionList(host, first, validity = "all") {
  host.innerHTML = "";
  if (!first.sessions.length) {
    host.appendChild(el("div", { class: "empty-state" }, validityParam(validity) ? t("No sessions match this filter.")
      : t("No laps found. Once your recorder client uploads a lap, it'll show up here.")));
    return;
  }
  const list = el("div", { class: "sessions" });
  const footer = el("div", { class: "sessions__more" });
  host.appendChild(list);
  host.appendChild(footer);
  let shown = 0;
  const add = (page) => {
    page.sessions.forEach((s) => list.appendChild(sessionRow(s)));
    shown += page.sessions.length;
    footer.innerHTML = "";
    footer.appendChild(el("span", { class: "subtitle" }, tp("{0} of {1} session", "{0} of {1} sessions", page.total, [shown, page.total])));
    if (shown < page.total) {
      const more = el("button", { type: "button", class: "btn btn--ghost", "data-more": "sessions" }, t("More sessions"));
      more.addEventListener("click", async () => {
        more.disabled = true;
        try {
          add(await api.dashboardSessions({ offset: shown, validity: validityParam(validity) }));
        } catch (err) {
          more.disabled = false;
          footer.appendChild(el("div", { class: "notice notice--error" }, err.message));
        }
      });
      footer.appendChild(more);
    }
  };
  add(first);
}
