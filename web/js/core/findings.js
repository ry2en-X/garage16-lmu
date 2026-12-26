// findings.js — readable text for the track-limits findings of server/laps/track_limits.py
//.
//
// A finding: { code, severity: invalid|review|info, tier: lmu|rule|heuristic|signal,
//              source, at, until, t, detail }.
// Findings linked from the next lap (a track-limits report LMU sent after the finish line)
// are stored separately (validation.linked) and listed with the others.

import { t } from "./i18n.js";

const ATTRIBUTION = () => ({
  this_lap: t("this lap"),
  previous_lap: t("previous lap"),
  ambiguous: t("unclear which lap"),
});

function points(d) {
  return d.points !== undefined && d.points !== null ? t(" = {0} warning points", [d.points]) : "";
}

const seconds = (x) => (typeof x === "number" ? x.toFixed(3) : "?");

// "engine speed 9400 (known: 8200)" for each signal of a car that does not fit (server/laps/lap_compare.py)
function carSignal(s) {
  const yesNo = (x) => (x ? t("yes") : t("no"));
  switch (s.signal) {
    case "rpm": return t("engine speed {0} rpm (known: {1})", [s.value, s.known]);
    case "gear": return t("gear {0} (known: up to {1})", [s.value, s.known]);
    case "tank": return t("tank {0} l (known: {1} l)", [s.value, s.known]);
    case "hybrid": return t("hybrid: {0} (known: {1})", [yesNo(s.value), yesNo(s.known)]);
    default: return s.signal;
  }
}

export function findingText(f) {
  const d = f.detail || {};
  switch (f.code) {
    case "game_invalidated": return t("LMU invalidated the lap");
    case "game_time_not_counted": return t("LMU does not count the lap time");
    case "game_lap_not_counted": return t("LMU does not count the lap");
    case "game_last_lap_time_withdrawn": return t("LMU withdrew the lap time after the line ({0} → {1})", [d.lap_time ?? "?", d.became ?? "?"]);
    case "game_lap_time_changed": return t("LMU changed the lap time after the line ({0} → {1})", [d.lap_time ?? "?", d.became ?? "?"]);
    case "no_lap_time": return t("LMU reported no lap time");
    case "pit_lane": return t("Pit lane during the lap");
    case "sector_times_implausible": return t("Implausible sector times from LMU");
    case "track_limits_points": return t("Track-limits steps from LMU (+{0}{1}; {2})", [d.added ?? 1, points(d), ATTRIBUTION()[d.attribution] || ATTRIBUTION().this_lap]);
    case "track_limits_points_previous_lap": return t("Track-limits steps right after the line (+{0}) — counted for the previous lap", [d.added ?? 1]);
    case "late_track_limits": return t("Track-limits steps {0} s after the finish line (+{1}{2}; {3})", [d.seconds_after_line ?? 0, d.added ?? 1, points(d), ATTRIBUTION()[d.attribution] || ATTRIBUTION().ambiguous]);
    case "four_wheels_off": return t("All four wheels off the track ({0} s)", [d.seconds ?? "?"]);
    case "client_invalid": return t("Rejected by the client (pit lane or the game's flags)");
    case "client_invalid_unexplained": return t("Rejected by a 0.9.3 client — only track-limits steps explain it (a pit-lane visit cannot be ruled out)");
    case "edge_exceeded": return t("Beyond the track edge by {0} m (approximate)", [d.beyond_m ?? "?"]);
    case "short_distance": return t("Lap {0} m shorter than usual on this layout", [d.short_by ?? "?"]);
    case "penalty_added": return t("Penalty received from LMU");
    case "wheels_off": return t("{0} wheels off the track", [d.wheels ?? 2]);
    case "signal_unreliable": return t("Signal ignored as implausible: {0}", [f.source]);
    case "not_verifiable": return t("No track-limits data in this lap — it cannot be checked");
    // The decision layer (server/laps/lap_decision.py)
    case "signals_missing": return t("Signals this client version always records are missing: {0}", [[...(d.missing || []), ...(d.empty || []), ...(d.unreadable || [])].join(", ") || "?"]);
    case "insufficient_evidence": return t("Only one independent track-limits signal could be checked");
    case "coverage_gap": return t("No telemetry for {0} s", [d.seconds ?? "?"]);
    case "low_frame_rate": return t("Only {0} frames per second", [d.frame_rate_hz ?? "?"]);
    case "position_jump": return t("Lap distance jumps {0} m ahead (speed allows {1} m)", [d.advance_m ?? "?", d.by_speed_m ?? "?"]);
    case "speed_distance_mismatch": return t("Speed trace and lap distance disagree (ratio {0})", [d.ratio ?? "?"]);
    case "implausible_acceleration": return t("Implausible acceleration ({0} G)", [d.g ?? "?"]);
    case "frozen_samples": return t("{0} s of repeated samples while the time advanced", [d.seconds ?? "?"]);
    case "telemetry_reused": return t("This exact file was already uploaded by another driver");
    // V1.0.9: the measured time, and the comparison with laps already stored (server/laps/lap_compare.py)
    case "lap_time_mismatch": return t("Reported lap time {0} s, but the telemetry takes {1} s (difference {2} s, allowed {3} s)", [seconds(d.lap_time), seconds(d.telemetry_s), seconds(d.difference_s), d.limit_s ?? "?"]);
    case "lap_time_repeated": return t("LMU showed no new time after this lap, only that of an earlier lap ({0} s)", [seconds(d.lap_time)]);
    case "sector_times_mismatch": return t("Sector {0} ends at {1} s according to the sector times, at {2} s according to the telemetry", [d.sector ?? "?", seconds(d.reported_s), seconds(d.measured_s)]);
    case "track_length_mismatch": return t("The lap ends after {0} m, laps on this layout usually after {1} m", [d.length_m ?? "?", d.usual_m ?? "?"]);
    case "track_path_mismatch": return t("On {0} % of the lap the car is not where this layout runs", [d.share_pct ?? "?"]);
    case "car_signals_mismatch": return t("Does not fit this car: {0}", [(d.signals || []).map(carSignal).join(", ") || "?"]);
    case "class_mismatch": return t("Reported class: {0}", [d.class ?? "?"]);
    case "telemetry_near_copy": return d.own
      ? t("{0} % identical to lap {1} by the same driver", [d.share_pct ?? "?", d.lap_id ?? "?"])
      : t("{0} % identical to lap {1} by another driver", [d.share_pct ?? "?", d.lap_id ?? "?"]);
    case "lap_time_whole_seconds": return d.telemetry_s !== undefined
      ? t("Lap time exactly {0} s, sectors add up exactly (telemetry {1} s, difference {2} s)", [d.lap_time, d.telemetry_s, d.difference_s])
      : t("Lap time exactly {0} s, sectors add up exactly", [d.lap_time]);
    case "check_failed": return t("The check could not run on this file");
    case "unsupported_inputs": return t("Check inputs from a newer server version");
    default: return f.code;
  }
}

// A rule's name without the numbers of one finding (the admin's rule table).
export function ruleTitle(code) {
  return {
    game_invalidated: t("LMU invalidated the lap"),
    game_time_not_counted: t("LMU does not count the lap time"),
    game_lap_not_counted: t("LMU does not count the lap"),
    game_last_lap_time_withdrawn: t("LMU withdrew the lap time after the line"),
    game_lap_time_changed: t("LMU changed the lap time after the line"),
    no_lap_time: t("LMU reported no lap time"),
    pit_lane: t("Pit lane during the lap"),
    sector_times_implausible: t("Implausible sector times from LMU"),
    client_invalid: t("Rejected by the client (pit lane or the game's flags)"),
    client_invalid_unexplained: t("Rejected by a 0.9.3 client, only track-limits steps explain it"),
    track_limits_points: t("Track-limits steps from LMU"),
    late_track_limits: t("Track-limits steps right after the finish line"),
    track_limits_points_previous_lap: t("Track-limits steps counted for the previous lap"),
    four_wheels_off: t("All four wheels off the track"),
    edge_exceeded: t("Beyond the track edge (approximate)"),
    short_distance: t("Shorter than the usual lap on this layout"),
    penalty_added: t("Penalty received from LMU"),
    wheels_off: t("Wheels off the track"),
    signal_unreliable: t("Signal ignored as implausible"),
    not_verifiable: t("No track-limits data (not checkable)"),
    signals_missing: t("Expected signals missing"),
    insufficient_evidence: t("Too few independent signals"),
    coverage_gap: t("Gap in the telemetry"),
    low_frame_rate: t("Too few frames per second"),
    position_jump: t("Lap distance jumps ahead"),
    speed_distance_mismatch: t("Speed and lap distance disagree"),
    implausible_acceleration: t("Implausible acceleration"),
    frozen_samples: t("Repeated samples"),
    telemetry_reused: t("File uploaded by another driver"),
    lap_time_mismatch: t("Lap time does not match the telemetry"),
    lap_time_repeated: t("No new lap time from LMU"),
    sector_times_mismatch: t("Sector times do not match the telemetry"),
    track_length_mismatch: t("Lap length does not match the layout"),
    track_path_mismatch: t("Position does not match the layout"),
    car_signals_mismatch: t("Telemetry does not fit the car"),
    class_mismatch: t("New class for this car"),
    telemetry_near_copy: t("Almost identical to a stored lap"),
    lap_time_whole_seconds: t("Lap time on whole seconds"),
    check_failed: t("Check failed"),
    unsupported_inputs: t("Check inputs from a newer server"),
  }[code] || code;
}

export function tierText(tier) {
  return {
    lmu: t("LMU verdict"),
    rule: t("Garage16 rule"),
    heuristic: t("measurement (review only)"),
    signal: t("signal"),
    quality: t("data quality (review only)"),
  }[tier] || "";
}

// Every finding of a stored verdict, own and linked, in one list.
export function allFindings(validation) {
  if (!validation) return [];
  return [...(validation.findings || []), ...(validation.linked || [])];
}

// one line of the admin review: what, where, how sure, from which signal
export function findingLine(f) {
  const where = f.at !== undefined && f.at !== null ? ` @ ${Math.round(f.at)} m` : "";
  const tier = tierText(f.tier);
  return `${findingText(f)}${where} — ${tier ? `${tier}, ` : ""}${f.source}`;
}
