// pages/admin_review.js — V1.0.5: the admin's review in bulk. Open laps grouped by session and by the
// place on the track, a map of the place, "release all" / "reject all" per group, the automatic
// release (off by default) and the laps whose time is exactly whole seconds (data hint).

import { trackLabel } from "../core/tracks.js";
import { ink } from "../core/theme.js";
import { api } from "../core/api.js";
import { el, formatLapTime, formatDate } from "../core/format.js";
import { t } from "../core/i18n.js";
import { link } from "../core/link.js";
import { ruleTitle } from "../core/findings.js";
import { mapGeometry } from "./admin_review_map.js";

const SVG = "http://www.w3.org/2000/svg";

function svg(name, attrs = {}) {
  const node = document.createElementNS(SVG, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}

export function mapElement(outline, places) {
  const geo = mapGeometry(outline, places);
  if (!geo) return el("div", { class: "subtitle" }, t("No outline yet."));
  const root = svg("svg", { viewBox: `0 0 ${geo.width} ${geo.height}`, width: geo.width, height: geo.height, class: "review__map", role: "img", "aria-label": t("Map of the place") });
  root.appendChild(svg("path", { d: geo.path, fill: "none", stroke: "currentColor", "stroke-width": 2.2, opacity: 0.7 }));
  geo.markers.forEach((m) => {
    root.appendChild(svg("circle", { cx: m.x, cy: m.y, r: 5, fill: ink("#E0472B"), "data-at": Math.round(m.at) }));
  });
  return root;
}

function spotText(group) {
  if (!group.spot_m) return t("no place on the lap");
  const [a, b] = group.spot_m;
  return a === b ? `${a} m` : `${a} – ${b} m`;
}

function settingsCard(token, state, reload) {
  const enabled = el("input", { type: "checkbox", id: "autoRel", checked: state.enabled ? "checked" : undefined });
  enabled.checked = !!state.enabled;
  const days = el("input", { type: "number", min: "1", max: "90", value: String(state.days), style: "width:5em;" });
  const out = el("div");
  const save = el("button", { class: "btn" }, t("Save"));
  save.addEventListener("click", async () => {
    out.innerHTML = "";
    try {
      await api.adminSetAutoRelease(token, enabled.checked, Number(days.value));
      await reload();
    } catch (err) {
      out.appendChild(el("div", { class: "notice notice--error" }, err.message));
    }
  });
  return el("div", { class: "card", "data-auto-release": "" }, [
    el("h2", {}, t("Automatic release")),
    el("p", { class: "subtitle" }, t("Releases a waiting lap after the chosen number of days when LMU counted it, gave no track-limits points and the only finding is \"all four wheels off\". Off by default; every release is written to the audit log.")),
    el("div", { class: "inline-form" }, [
      el("label", {}, [enabled, " ", t("Release automatically")]),
      el("label", {}, [t("after"), " ", days, " ", t("days")]),
      save,
    ]),
    out,
  ]);
}

function groupCard(token, group, reload) {
  const out = el("div");
  const mapBox = el("div", { class: "review__mapbox" });
  let mapLoaded = false;
  const showMap = el("button", { class: "btn btn--ghost" }, t("Show map"));
  showMap.addEventListener("click", async () => {
    if (mapLoaded) { mapBox.innerHTML = ""; mapLoaded = false; return; }
    mapLoaded = true;
    try {
      const outline = await api.adminReviewOutline(token, group.session.track_name);
      mapBox.innerHTML = "";
      mapBox.appendChild(mapElement(outline, group.places_m));
    } catch (err) {
      mapLoaded = false;
      mapBox.innerHTML = "";
      mapBox.appendChild(el("div", { class: "subtitle" }, err.status === 404 ? t("No outline yet.") : err.message));
    }
  });
  const decide = (decision) => async () => {
    const note = window.prompt(decision === "invalidate" ? t("Reason for invalidating these laps:") : t("Note (optional):"), "");
    if (note === null) return;
    try {
      await api.adminReviewBatch(token, group.laps.map((l) => l.id), decision, note || undefined);
      await reload();
    } catch (err) {
      out.appendChild(el("div", { class: "notice notice--error" }, err.message));
    }
  };
  const s = group.session;
  return el("div", { class: "card", "data-review-group": group.key }, [
    el("div", { class: "card-row" }, [
      el("div", {}, [
        el("strong", { title: s.track_name }, `${trackLabel(s.track_name)} — ${s.car_model}`),
        el("div", { class: "subtitle", style: "margin:2px 0 0;" },
          t("Driver: {0} — {1} laps at {2} — {3}", [s.driver_name, group.count, spotText(group), group.codes.map(ruleTitle).join(", ") || "—"])),
      ]),
      el("span", { class: "tag" }, s.started ? formatDate(new Date(s.started * 1000).toISOString()) : ""),
    ]),
    el("div", { class: "subtitle" }, group.laps.map((l) => `#${l.lap_number} ${formatLapTime(l.lap_time)}`).join(" · ")),
    el("div", { class: "inline-form", style: "margin-top:8px;" }, [
      el("a", { class: "btn btn--ghost", href: link.analysis({ a: group.laps[0].id }) }, t("Analyse")),
      showMap,
      el("button", { class: "btn", "data-batch": "invalidate", onclick: decide("invalidate") }, t("Reject all")),
      el("button", { class: "btn btn--ghost", "data-batch": "clear", onclick: decide("clear") }, t("Release all")),
    ]),
    mapBox,
    out,
  ]);
}

function hintsCard(token, hints, reload) {
  const rows = hints.map((h) => {
    const d = h.detail || {};
    const diff = d.telemetry_s !== undefined ? t("telemetry {0} s ({1} s)", [d.telemetry_s, d.difference_s]) : t("no telemetry duration");
    return el("li", { "data-hint-lap": String(h.id), title: h.track_name }, [
      `${trackLabel(h.track_name)} — ${h.car_model} — ${h.driver_name}: ${formatLapTime(h.lap_time)} — ${diff} `,
      el("a", { href: link.analysis({ a: h.id }) }, t("Analyse")), " ",
      el("button", { class: "btn btn--ghost", onclick: async () => { await api.adminReviewBatch(token, [h.id], "clear", "data hint checked"); await reload(); } }, t("Lap counts")),
    ]);
  });
  return el("div", { class: "card", "data-hints": "" }, [
    el("h2", {}, t("Lap times on whole seconds")),
    el("p", { class: "subtitle" }, t("The lap time is exactly whole seconds and the sectors add up to it exactly — possibly a fallback value, not a measurement. The laps keep counting until you decide.")),
    el("ul", { class: "review__findings" }, rows),
  ]);
}

export async function renderReviewGroups(token) {
  const wrap = el("div", { "data-review-groups": "" });
  async function reload() {
    wrap.innerHTML = "";
    let data;
    try {
      data = await api.adminReviewGroups(token);
    } catch (err) {
      wrap.appendChild(el("div", { class: "notice notice--error" }, err.message));
      return;
    }
    wrap.appendChild(settingsCard(token, data.auto_release, reload));
    if (data.auto_released && data.auto_released.length) {
      wrap.appendChild(el("div", { class: "notice" }, t("{0} laps were released automatically just now.", [data.auto_released.length])));
    }
    if (data.data_hints && data.data_hints.length) wrap.appendChild(hintsCard(token, data.data_hints, reload));
    wrap.appendChild(el("h2", {}, t("Waiting laps by session and place")));
    if (!data.groups.length) wrap.appendChild(el("div", { class: "empty-state" }, t("Nothing to review.")));
    data.groups.forEach((g) => wrap.appendChild(groupCard(token, g, reload)));
  }
  await reload();
  return wrap;
}
