// core/lap_mark.js — V1.1 (B1): the ONE mark of a lap that does not (or may not) count, the muted time, the
// reason in plain words and the filter all / only valid / only invalid. Every list of own laps uses these, so a
// lap looks the same everywhere. The fields are those of server/laps/lap_marks.py (is_valid, review_status,
// lap_time_source, counts, reasons); dashboard session rows call is_valid "v".

import { el, formatLapTime } from "./format.js";
import { t } from "./i18n.js";
import { ruleTitle } from "./findings.js";

// ------------------------------------------------------------------ what a lap is

const validOf = (lap) => (lap.is_valid ?? lap.v) !== false && (lap.is_valid ?? lap.v) !== 0;

// null (a normal lap) | "measured" | "invalid" | "review" | "not_scored" | "set_aside" | "not_counted"
export function lapState(lap) {
  if (!lap) return null;
  if (lap.lap_time_source === "measured") return "measured";   // first: a measured lap is always invalid too
  if (!validOf(lap)) return "invalid";
  if (lap.review_status === "held" || lap.review_status === "pending") return "review";
  if (lap.review_status === "not_scored") return "not_scored";
  if (lap.review_status === "quarantined") return "set_aside";
  return lap.counts === false ? "not_counted" : null;          // a team mate's lap: no reasons, only that
}

// whether a lap may be somebody's best (a "pending" one counts until an admin has looked)
export const lapCounts = (lap) => !!lap && Boolean(lap.counts ?? (validOf(lap) && lapState(lap) === null));

const LABEL = () => ({
  invalid: t("Invalid"), review: t("In review"), not_scored: t("Not scored"), measured: t("Measured time"),
  set_aside: t("Set aside"), not_counted: t("Not counted"),
});
// a symbol per state: the badge never depends on its colour alone (and red is also the Hypercar colour)
const SYMBOL = { invalid: "✕", review: "?", not_scored: "⊘", measured: "≈", set_aside: "!", not_counted: "–" };
const HINT = () => ({
  invalid: t("This lap is invalid. It is stored and can be analysed, but it does not count."),
  review: t("An admin looks at this lap."),
  not_scored: t("You left the track on this lap, and it is no best. It is stored and can be analysed, but it does not count, and nobody has to check it. If it becomes your best later, an admin looks at it."),
  measured: t("LMU gave no time for this lap. Garage16 measured it from the recording, finish line to finish line. It never counts."),
  set_aside: t("The stored telemetry file no longer matches what was uploaded. The lap was set aside until an admin has checked it."),
  not_counted: t("Valid, but it does not count: in review, not scored or set aside."),
});

export function lapStateText(lap) {
  const state = lapState(lap);
  if (!state) return "";
  if (state === "review") {
    return lap.counts === false ? `${HINT().review} ${t("It does not count until then.")}` : `${HINT().review} ${t("It counts until then.")}`;
  }
  return HINT()[state];
}

// ------------------------------------------------------------------ why

const TELEMETRY = () => ({
  telemetry_missing: t("The recording of this lap is no longer on the server."),
  telemetry_unreadable: t("The recording of this lap cannot be read."),
  telemetry_too_few_samples: t("The recording of this lap holds too few measurements to draw anything."),
  telemetry_no_distance: t("The recording of this lap has no usable distance, so nothing can be drawn along the track."),
  telemetry_too_short: t("The recorded stretch of this lap is too short to analyse."),
  telemetry_restart: t("The recording of this lap starts again in the middle, so it cannot be drawn."),
  telemetry_changed: t("The recording no longer matches what was uploaded."),
  no_common_stretch: t("The two laps have no stretch of track in common."),
  no_position_data: t("This recording has no position data."),
});

// the sentence for an unusable recording, or null for a code this page does not know
export const telemetryErrorText = (code) => TELEMETRY()[code] || null;

const DATA_REASON = () => ({
  telemetry_unreadable: t("The recording cannot be read"),
  telemetry_too_few_samples: t("Too few measurements"),
  telemetry_incomplete: t("The recording is incomplete"),
  telemetry_duration_mismatch: t("Lap time does not match the telemetry"),
  telemetry_implausible: t("Implausible telemetry"),
  integrity_failed: t("The recording no longer matches what was uploaded"),
});

// one reason of server/laps/lap_marks.py in plain words: "Track limits, corner 5"
export function reasonText(reason) {
  if (!reason) return "";
  let text;
  if (reason.kind === "track_limits") text = t("Track limits");
  else if (reason.code === "new_driver_record") text = t("A new driver's fastest lap");
  else if (reason.kind === "admin") text = reason.text ? t("Set by an admin: {0}", [reason.text]) : t("Set by an admin");
  else if (reason.kind === "no_lap_time") text = t("LMU reported no lap time");
  else text = DATA_REASON()[reason.code] || ruleTitle(reason.code);
  return Number.isFinite(reason.corner) ? `${text}, ${t("corner {0}", [reason.corner])}` : text;
}

// the most telling reason of a lap ("" for a normal lap, or where the server sends none)
export function lapReason(lap) {
  if (!lapState(lap)) return "";
  if (lap.reasons && lap.reasons.length) return reasonText(lap.reasons[0]);
  return Array.isArray(lap.invalid_reason) ? lap.invalid_reason.join(" · ") : "";
}

// ------------------------------------------------------------------ the mark

export function lapBadge(lap) {
  const state = lapState(lap);
  if (!state) return null;
  const why = [...new Set((lap.reasons || []).map(reasonText))];
  return el("span", {
    class: `lapmark lapmark--${state}`, "data-mark": state, ...(lap.review_status ? { "data-review": lap.review_status } : {}),
    title: [lapStateText(lap), ...why].filter(Boolean).join("\n"),
  }, [el("span", { class: "lapmark__sym", "aria-hidden": "true" }, SYMBOL[state]), LABEL()[state]]);
}

// badge and reason together (null for a normal lap)
export function lapMark(lap, { reason = true } = {}) {
  const badge = lapBadge(lap);
  if (!badge) return null;
  const why = reason ? lapReason(lap) : "";
  return el("span", { class: "lapmark-line" }, [badge, why ? el("span", { class: "lapmark__why" }, why) : null]);
}

// the time and, under it, the mark — one table cell, so a phone shows the mark without scrolling sideways
export const lapTimeCell = (lap, time = lapTimeNode(lap)) => el("div", { class: "lap-cell" }, [time, lapMark(lap)]);

// the class for a time that does not count (nothing for one that does)
export const mutedClass = (lap) => (lapState(lap) && !lapCounts(lap) ? " lap-time--muted" : "");

export const lapTimeNode = (lap, time = lap.lap_time ?? lap.t, cls = "") =>
  el("span", { class: `lap-time${mutedClass(lap)}${cls ? ` ${cls}` : ""}` }, formatLapTime(time));

// ------------------------------------------------------------------ the filter

export const VALIDITIES = ["all", "valid", "invalid"];
export const readValidity = (search = window.location.search) => {
  const value = new URLSearchParams(search).get("validity");
  return VALIDITIES.includes(value) ? value : "all";
};
// the choice in the address bar, so the view can be shared and linked (no new history entry, nothing redrawn)
export function writeValidity(value) {
  const url = new URL(window.location.href);
  if (value === "all") url.searchParams.delete("validity");
  else url.searchParams.set("validity", value);
  window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
}
export const validityParam = (value) => (value === "valid" || value === "invalid" ? value : undefined);
export const matchesValidity = (lap, value) => !validityParam(value) || validOf(lap) === (value === "valid");

// three buttons; onChange(value) after the address was updated
export function validityFilter(value, onChange) {
  const labels = { all: t("All laps"), valid: t("Valid only"), invalid: t("Invalid only") };
  const buttons = VALIDITIES.map((v) => el("button", {
    type: "button", class: `btn btn--ghost btn--sm${v === value ? " active" : ""}`, "data-validity": v, "aria-pressed": v === value ? "true" : "false",
  }, labels[v]));
  for (const button of buttons) {
    button.addEventListener("click", () => {
      const next = button.dataset.validity;
      for (const b of buttons) {
        b.classList.toggle("active", b === button);
        b.setAttribute("aria-pressed", b === button ? "true" : "false");
      }
      writeValidity(next);
      onChange(next);
    });
  }
  return el("div", { class: "validity-filter", role: "group", "aria-label": t("Validity") }, buttons);
}
