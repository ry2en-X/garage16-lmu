// pages/driver.js — public driver profile. No auth required,
// linked to from leaderboard rows and team member lists (§5).

import { loadError } from "../core/load_error.js";
import { api } from "../core/api.js";
import { renderActivityList } from "../core/activity.js";
import { el, formatLapTime, formatDate, recordTypeLabel, roleLabel } from "../core/format.js";

import { t, tp } from "../core/i18n.js";
import { loadTrackNames, trackLabel } from "../core/tracks.js";
import { lapCountsSection } from "./lap_counts.js";
import { link } from "../core/link.js";
import { classDot } from "../core/class_mark.js";
import { copyLinkButton } from "../core/copy_link.js";
import { setTitle } from "../core/router.js";
import { progressSection } from "./driver_progress.js";
import { helpNote } from "../analysis/help.js";
import { store } from "../core/state.js";
export async function renderDriverProfile(container, driverId) {
  let profile;
  try {
    // V1.0.5 WP-E: profile, records and the progress overview in ONE request (before: profile, then progress)
    [profile] = await Promise.all([api.driverProfile(driverId, "progress"), loadTrackNames()]);
  } catch (err) {
    container.appendChild(loadError(err));
    return;
  }

  container.appendChild(el("div", { class: "page-head" }, [
    el("h1", {}, profile.display_name),
    copyLinkButton(() => link.driver(profile.driver_id || driverId, profile.display_name)),   // V1.0.2
  ]));
  container.appendChild(el("p", { class: "subtitle" }, t("Garage16 Driver")));
  setTitle(profile.display_name, container);

  // --- Statistics ---
  // V1.0.5 WP-E: "Laps" was the number of OFFICIAL laps — the API shows all uploaded ones. Say which is which.
  // V1.0.9: uploaded = valid + invalid + in review (V1.1: + not scored), for everyone to see; an older server (no laps_review) keeps the
  // official laps with "uploaded · valid"
  const figures = lapFigures(profile);
  // V1.1: on your own profile the numbers open the laps behind them (the lap picker, filtered)
  const own = store.getSession()?.driverId === profile.driver_id;
  const ownLaps = own ? { uploaded: link.analysis(), valid: link.analysis({ validity: "valid" }), invalid: link.analysis({ validity: "invalid" }) } : {};
  container.appendChild(
    el("div", { class: "card driver-stats" }, [
      figures
        ? el("div", { class: "driver-stats__row driver-stats__laps" }, figures.map(([key, value, label]) => _stat(value, label, null, null, key, ownLaps[key])))
        : null,
      figures ? helpNote(profile.laps_not_scored > 0 ? `${lapFiguresHelp()} ${t("Not scored: you left the track, and the lap was no best. It does not count, and nobody has to check it.")}` : lapFiguresHelp(), { className: "driver-stats__help" }) : null,
      el("div", { class: "driver-stats__row" }, [
        figures ? null : _stat(profile.total_laps, t("Official laps"), officialLapsHelp(), lapsDetail(profile)),
        _stat(profile.tracks_driven, t("Tracks")),
        _stat(profile.cars_driven, t("Cars")),
        _stat(profile.personal_records.length, t("Personal Records")),
      ]),
    ])
  );

  container.appendChild(lapCountsSection(profile.driver_id || driverId));   // V1.1: only on your own page

  // --- Teams ---
  if (profile.teams.length) {
    container.appendChild(el("h2", {}, t("Teams")));
    const teamsCard = el("div", { class: "card" });
    profile.teams.forEach((membership) => {
      teamsCard.appendChild(
        el("div", { class: "card-row" }, [
          el("a", { href: link.team(membership.team_id, membership.team_name) }, [el("strong", {}, membership.team_name)]),
          el("span", { class: "tag" }, roleLabel(membership.role)),
        ])
      );
    });
    container.appendChild(teamsCard);
  }

  // --- Personal Records: one block per track, the track driven last first ---
  container.appendChild(el("h2", {}, t("Personal Records")));
  if (!profile.personal_records.length) {
    container.appendChild(el("div", { class: "empty-state" }, t("No valid laps recorded yet.")));
  } else {
    groupRecords(profile.personal_records).forEach((group, i) => container.appendChild(trackGroup(group, i === 0)));
  }

  // --- Progress (V1.0.3) ---
  container.appendChild(progressSection(profile.driver_id || driverId, profile.progress));

  // --- Recent Activity ---
  container.appendChild(el("h2", {}, t("Recent Activity")));
  // One row per lap, every record it set as a badge (activity.js)
  container.appendChild(renderActivityList(profile.recent_activity, { limit: 15 }));
}

function _stat(value, label, help, detail, key, href) {
  return el("div", { style: "min-width:90px;", ...(key ? { "data-stat": key } : {}) }, [
    el("div", { style: "font-size:1.6em; font-weight:700;" }, href ? el("a", { href, class: "driver-stats__own", title: t("Show these laps") }, String(value)) : String(value)),
    el("div", { class: "subtitle", title: help || null }, help ? `${label} ?` : label),
    detail ? el("div", { class: "subtitle", style: "font-size:0.85em;" }, detail) : null,
  ]);
}

// V1.0.5 WP-E: what "official" means, and (where the profile says so) how many laps were uploaded / valid
export function officialLapsHelp() {
  return t("Official laps are valid laps that LMU and the server accepted and that no admin is holding back. Only they count for leaderboards and records.");
}

export function lapFigures(profile) {
  if (!Number.isFinite(profile.laps_review)) return null;
  return [
    ["uploaded", profile.laps_all, t("Uploaded")],
    ["valid", profile.laps_accepted, t("Valid")],
    ["invalid", profile.laps_invalid, t("Invalid")],
    ["review", profile.laps_review, t("In review")],
    ...(profile.laps_not_scored > 0 ? [["not_scored", profile.laps_not_scored, t("Not scored")]] : []),
  ];
}

export function lapFiguresHelp() {
  return t("Valid laps count for leaderboards and records, invalid laps do not. A lap in review waits for an admin's decision and is in neither number. A few older laps in review still count on the leaderboards until then.");
}

export function lapsDetail(profile) {
  if (!Number.isFinite(profile.laps_all) || profile.laps_all <= profile.total_laps) return null;
  return t("{0} uploaded · {1} valid", [profile.laps_all, profile.laps_valid]);
}

// V1.0.6 WP-4: one track's records in a <details> (keyboard and screen reader work as they are); 42 records were
// 6,400 px. The track driven last is open, the others closed.
export function trackGroup(group, open = false) {
  return el("details", { class: "driver-records__group", ...(open ? { open: "" } : {}) }, [
    el("summary", {}, [
      el("span", { class: "driver-records__track" }, group.label),
      el("span", { class: "driver-records__count" }, tp("{0} record", "{0} records", group.records.length)),
    ]),
    el("table", { class: "timing-table driver-records" }, [
      el("thead", {}, el("tr", {}, [t("Car"), t("Class"), t("Time"), t("Gap to Garage16 Best"), t("Set")].map((h) => el("th", {}, h)))),
      el("tbody", {}, group.records.map(recordRow)),
    ]),
  ]);
}

// V1.0.5 WP-E: records -> [{ label, records }] — one group per track (raw LMU string = one layout),
// the track driven last first. The server already sends them in this order; groups keep it.
export function groupRecords(records) {
  const groups = [];
  const byTrack = new Map();
  for (const r of records) {
    let group = byTrack.get(r.track_name);
    if (!group) {
      group = { track_name: r.track_name, label: trackLabel(r.track_name, r.track_display), records: [] };
      byTrack.set(r.track_name, group);
      groups.push(group);
    }
    group.records.push(r);
  }
  return groups;
}

// the gap to the Garage16 Best of the track and class: "Garage16 Best" for the holder, else "+0.532"
export function gapCell(r) {
  if (!Number.isFinite(r.class_best_time)) return el("td", {}, "—");
  const gap = r.lap_time - r.class_best_time;
  if (gap < 0.0005) return el("td", {}, el("span", { class: "tag tag--valid" }, t("Garage16 Best")));
  const who = r.class_best_driver_name ? `${t("Garage16 Best")}: ${formatLapTime(r.class_best_time)} · ${r.class_best_driver_name}` : null;
  return el("td", { class: "lap-gap", title: who }, `+${gap.toFixed(3)}`);
}

// V1.0.5 WP-E: the car MODEL is the name (as in the leaderboard); the livery of that lap sits small below it
export function recordRow(r) {
  const model = r.car_model || r.car_name;
  const livery = r.car_name && r.car_name !== model ? r.car_name : null;
  return el("tr", {}, [
    el("td", {}, [el("div", {}, model), livery ? el("div", { class: "subtitle", style: "font-size:0.8em; margin:0;" }, livery) : null]),
    el("td", {}, classDot(r.car_class)),
    el("td", {}, el("span", { class: "lap-time" }, formatLapTime(r.lap_time))),
    gapCell(r),
    el("td", {}, formatDate(r.set_at)),
  ]);
}
