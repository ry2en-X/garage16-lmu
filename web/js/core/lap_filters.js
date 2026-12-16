// core/lap_filters.js — V1.0.6 WP-3: the session kind badge and the track / car / kind filter bar that the
// Stint Analyzer's session list and the LapTime Analyzer's lap picker share.
//
// The choices come from the server's "facets" (every combination of track, car model and session type the
// driver has driven, with the lap count — one small query over ALL laps), not from the laps loaded so far,
// so a track whose laps are older than the first block is offered too. Every choice narrows the others
// (cars of the chosen track, kinds of the chosen car …); the laps themselves are filtered by the server.

import { el } from "./format.js";
import { t } from "./i18n.js";
import { trackLabel } from "./tracks.js";

// LMU's session types: 0–4 practice (and test day), 5–8 qualifying, 10–13 race; 9 (warm-up) and anything
// else is NOT one of the three — it gets no badge rather than a wrong one. Server: session_report.KIND_RANGES.
export const KIND_RANGES = { practice: [0, 4], qualifying: [5, 8], race: [10, 13] };
export const KINDS = Object.keys(KIND_RANGES);

export function sessionKind(type) {
  if (typeof type !== "number" || !Number.isInteger(type)) return null;
  for (const [kind, [low, high]] of Object.entries(KIND_RANGES)) if (type >= low && type <= high) return kind;
  return null;
}

export const kindLabel = (kind) => ({ practice: t("Practice"), qualifying: t("Qualifying"), race: t("Race") })[kind] || "";

// the badge of a session type; null (nothing) for a type that is none of the three
export function kindBadge(type) {
  const kind = sessionKind(type);
  return kind ? el("span", { class: `kind-badge kind-badge--${kind}`, "data-kind": kind }, kindLabel(kind)) : null;
}

const byText = (a, b) => String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });

// The values each choice may still take, given the other two: { tracks, cars, kinds } (sorted).
export function facetChoices(facets, sel = {}) {
  const rows = Array.isArray(facets) ? facets : [];
  const fits = (row, skip) => (skip === "track" || !sel.track || row.track_name === sel.track)
    && (skip === "car" || !sel.car || row.car_model === sel.car)
    && (skip === "kind" || !sel.kind || sessionKind(row.session_type) === sel.kind);
  const pick = (skip, value) => [...new Set(rows.filter((r) => fits(r, skip)).map(value).filter((v) => v))];
  return {
    tracks: pick("track", (r) => r.track_name).sort((a, b) => byText(trackLabel(a), trackLabel(b))),
    cars: pick("car", (r) => r.car_model).sort(byText),
    kinds: KINDS.filter((k) => pick("kind", (r) => sessionKind(r.session_type)).includes(k)),
  };
}

// state: { track, car, kind } ("" = all) — changed in place; onChange() after every change.
// useTrack / useKind: which of the choices to offer (the lap picker has no kind, a picker bound to a track no track).
export function createFilterBar({ facets, state, onChange, useTrack = true, useKind = false }) {
  const bar = el("div", { class: "stint-toolbar lap-filters", "data-lap-filters": "1" });
  const fill = (select, all, values, label, current) => {
    select.innerHTML = "";
    select.appendChild(el("option", { value: "" }, all));
    for (const v of values) select.appendChild(el("option", { value: v, ...(v === current ? { selected: "selected" } : {}) }, label(v)));
    select.value = current;
  };
  const trackSelect = el("select", { class: "input", "aria-label": t("Track"), "data-filter": "track" });
  const carSelect = el("select", { class: "input", "aria-label": t("Car"), "data-filter": "car" });
  const kindSelect = el("select", { class: "input", "aria-label": t("Session type"), "data-filter": "kind" });
  const refresh = () => {
    const c = facetChoices(facets, state);
    // a choice the others have ruled out falls back to "all"
    if (state.track && !c.tracks.includes(state.track)) state.track = "";
    if (state.car && !c.cars.includes(state.car)) state.car = "";
    if (state.kind && !c.kinds.includes(state.kind)) state.kind = "";
    if (useTrack) fill(trackSelect, t("All tracks"), c.tracks, trackLabel, state.track);
    fill(carSelect, t("All cars"), c.cars, (v) => v, state.car);
    if (useKind) fill(kindSelect, t("All session types"), c.kinds, kindLabel, state.kind);
  };
  const changed = (key, select) => () => { state[key] = select.value; refresh(); onChange(); };
  if (useTrack) { trackSelect.addEventListener("change", changed("track", trackSelect)); bar.appendChild(el("label", {}, [t("Track"), " ", trackSelect])); }
  carSelect.addEventListener("change", changed("car", carSelect));
  bar.appendChild(el("label", {}, [t("Car"), " ", carSelect]));
  if (useKind) { kindSelect.addEventListener("change", changed("kind", kindSelect)); bar.appendChild(el("label", {}, [t("Session type"), " ", kindSelect])); }
  refresh();
  bar.refresh = refresh;
  return bar;
}
