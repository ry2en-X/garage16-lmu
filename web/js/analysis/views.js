// analysis/views.js — V1.0.5: ready-made views of the lap analysis ("Overview · Braking · Corner exit ·
// Suspension / set-up"), chosen with one tap above the tiles.
//
// A view is a layout of the existing tile system (analysis/layout.js), only a different choice of
// tiles and channels. "Overview" is YOUR layout (the Garage16 standard, or the one made with
// "Customise view"); the other three are fixed and never overwrite it — the choice is remembered in
// this browser, the stored layout stays untouched.

import { LAYOUT_VERSION, sanitizeLayout } from "./layout.js";
import { t } from "../core/i18n.js";

export const VIEW_KEY = "garage16_analysis_view";
export const VIEW_IDS = ["overview", "braking", "exit", "setup"];

export const viewLabels = () => ({
  overview: t("Overview"),
  braking: t("Braking"),
  exit: t("Corner exit"),
  setup: t("Suspension / set-up"),
});

const chart = (channel, y, h = 4) => ({ type: "chart", channel, x: 0, y, w: 12, h });

// [{type, channel?, mode?, x, y, w, h}] in the stored shape of layout.js; channels the catalog does not have are dropped
const ITEMS = {
  braking: [
    { type: "summary", x: 0, y: 0, w: 12, h: 6 },
    { type: "delta", x: 0, y: 6, w: 12, h: 6 },
    chart("brake", 12, 4), chart("speed", 16, 4), chart("long_g", 20, 3),
    { type: "corners", x: 0, y: 23, w: 12, h: 8 },
    { type: "trackmap", mode: "brake", x: 0, y: 31, w: 6, h: 9 },
    { type: "coaching", x: 6, y: 31, w: 6, h: 9 },
    { type: "corner_detail", x: 0, y: 40, w: 12, h: 15 },
  ],
  exit: [
    { type: "summary", x: 0, y: 0, w: 12, h: 6 },
    { type: "delta", x: 0, y: 6, w: 12, h: 6 },
    chart("throttle", 12, 4), chart("speed", 16, 4), chart("steering", 20, 3), chart("lat_g", 23, 3),
    { type: "corners", x: 0, y: 26, w: 12, h: 8 },
    { type: "trackmap", mode: "throttle", x: 0, y: 34, w: 6, h: 9 },
    { type: "coaching", x: 6, y: 34, w: 6, h: 9 },
    { type: "corner_detail", x: 0, y: 43, w: 12, h: 15 },
  ],
  setup: [
    { type: "summary", x: 0, y: 0, w: 12, h: 6 },
    { type: "delta", x: 0, y: 6, w: 12, h: 5 },
    chart("lat_g", 11, 3), chart("heave_front", 14, 3), chart("heave_rear", 17, 3), chart("roll_front", 20, 3), chart("rake", 23, 3),
    { type: "tyres", x: 0, y: 26, w: 12, h: 9 },
    { type: "damper", x: 0, y: 35, w: 12, h: 7 },
    { type: "physics", x: 0, y: 42, w: 12, h: 2 },
    { type: "events", x: 0, y: 44, w: 6, h: 9 },
    { type: "health", x: 6, y: 44, w: 6, h: 9 },
  ],
};

export function isView(value) {
  return VIEW_IDS.includes(value);
}

// The layout of a ready-made view (null for "overview": that is the user's own layout).
export function viewLayout(id, { validChannels, colors } = {}) {
  if (!ITEMS[id]) return null;
  const layout = sanitizeLayout({ version: LAYOUT_VERSION, layout: ITEMS[id] }, { validChannels });
  return colors ? { ...layout, colors: { ...colors } } : layout;
}

export function readView(storage) {
  try {
    const value = storage.getItem(VIEW_KEY);
    return isView(value) ? value : "overview";
  } catch {
    return "overview";
  }
}

export function saveView(storage, id) {
  try {
    if (id === "overview") storage.removeItem(VIEW_KEY);
    else storage.setItem(VIEW_KEY, id);
  } catch {
    /* a browser that refuses to store: the view still changes for this visit */
  }
}

// The switch above the tiles: one button per view, the chosen one pressed. `onChoose(id)`.
export function renderViewSwitch(el, current, onChoose) {
  const labels = viewLabels();
  return el("div", { class: "analysis-views", role: "group", "aria-label": t("View") },
    VIEW_IDS.map((id) => el("button", {
      type: "button", class: `analysis-views__btn${id === current ? " analysis-views__btn--on" : ""}`,
      "aria-pressed": id === current ? "true" : "false", "data-view": id, onclick: () => onChoose(id),
    }, labels[id])));
}
