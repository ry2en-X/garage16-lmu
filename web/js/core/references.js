// core/references.js — V1.1: the reference lap times of "Ohne Speed" (GET /public/reference-times).
// A best lap is only compared with the hotlap, the median of a stint only with the race pace. Patch, date
// and source are always shown with a figure, and a reference is never marked like a record. Without a
// reference nothing is shown at all.

import { api } from "./api.js";
import { el, formatLapTime } from "./format.js";
import { locale, t } from "./i18n.js";

const PERCENTS = [100, 101, 102, 103, 104, 105, 106, 107];

// -> { source: {name, url}, byClass: {class: reference} } or null (none, or the server cannot say)
export async function loadReferences(trackName) {
  if (!trackName) return null;
  try {
    const body = await api.referenceTimes(trackName);
    return usable(body && body.source, body && body.references);
  } catch {
    return null;
  }
}

function usable(source, references) {
  if (!source || !Array.isArray(references) || !references.length) return null;
  return { source, byClass: Object.fromEntries(references.map((r) => [r.car_class, r])) };
}

const TRACKS_PER_REQUEST = 40;   // the server takes 50

// The same for several tracks -> Map(track name -> as loadReferences); one request instead of one per track
export async function loadReferencesOfTracks(trackNames) {
  const names = [...new Set(trackNames.filter(Boolean))];
  const parts = [];
  for (let i = 0; i < names.length; i += TRACKS_PER_REQUEST) parts.push(names.slice(i, i + TRACKS_PER_REQUEST));
  const found = new Map();
  await Promise.all(parts.map(async (part) => {
    try {
      const body = await api.referenceTimesOfTracks(part);
      for (const track of body.tracks) found.set(track.track_name, usable(body.source, track.references));
    } catch { /* none: nothing is shown */ }
  }));
  return found;
}

// 101.8 = 1.8 % slower than the hotlap; null without a driven hotlap (server/references/ohne_speed.py)
export function hotlapPercent(bestLap, ref) {
  const hotlap = ref && !ref.calculated ? ref.hotlap : null;
  if (!(bestLap > 0) || !(hotlap > 0)) return null;
  return Math.round((bestLap / hotlap) * 1000) / 10;
}

// The level of a stint's median and what is missing to the next better one; the limits are the server's
// (race_pace_level): a level is reached when the median is not slower than its slowest step.
export function paceLevel(median, ref) {
  const steps = ref && ref.race_pace;
  if (!(median > 0) || !steps || steps.length !== PERCENTS.length) return null;
  const limits = new Map(steps.map((s) => [s.level, s.lap_time]));   // the slowest step of a level comes last
  const levels = [...limits.keys()];
  let at = levels.findIndex((name) => median <= limits.get(name) + 1e-6);
  if (at < 0) at = levels.length - 1;
  const next = at > 0 ? levels[at - 1] : null;
  return { level: levels[at], next, seconds: next ? median - limits.get(next) : null };
}

const number = (value, min, max = min) => value.toLocaleString(locale(), { minimumFractionDigits: min, maximumFractionDigits: max });

export const percentText = (value) => t("{0}%", [number(value, 1)]);

// "Good, 0.9 s to Competitive" (the level names are the source's own, in both languages)
export function levelText(level) {
  if (!level.next) return level.level;
  return t("{0}, {1} s to {2}", [level.level, number(level.seconds, level.seconds < 0.1 ? 3 : 1), level.next]);
}

// the source gives hundredths
export const referenceTime = (seconds) => formatLapTime(seconds).replace(/(\.\d\d)\d$/, "$1");

export const patchText = (ref) => (ref.patch ? t("patch {0}", [ref.patch]) : t("patch not stated"));

function dayText(ref) {
  const day = ref.as_of || String(ref.fetched_at || "").slice(0, 10);
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return "";
  const text = date.toLocaleDateString(locale(), { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" });
  return ref.as_of ? t("as of {0}", [text]) : t("fetched {0}", [text]);
}

// "Reference times: Ohne Speed · as of 22.12.2026" — under every block that shows one. `shown`: the references in it.
export function sourceNote(source, shown) {
  const days = [...new Set(shown.map(dayText).filter(Boolean))];
  return el("p", { class: "ref-source" }, [
    t("Reference times:"), " ",
    el("a", { href: source.url, target: "_blank", rel: "noopener" }, source.name),
    days.length ? ` · ${days.join(", ")}` : null,
  ]);
}
