// pages/admin_review.js — V1.0.5: the admin's review in bulk. Open laps grouped by session and by the
// place on the track, a map of the place, "release all" / "reject all" per group, the automatic
// release (off by default) and the laps whose time is exactly whole seconds (data hint).

import { trackLabel } from "../core/tracks.js";
import { ink } from "../core/theme.js";
import { api } from "../core/api.js";
import { ADMIN_SESSION } from "../core/admin_store.js";
import { el, formatLapTime, formatDate } from "../core/format.js";
import { t, tp } from "../core/i18n.js";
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

// V1.2: Garage16's own measurements (four wheels off, beyond the edge) on or off; LMU's own signals always apply
export function ownRulesCard(token, state, done) {
  const out = el("div");
  const on = !!state.enabled;
  const change = el("button", { class: on ? "btn btn--ghost" : "btn", "data-own-rules": on ? "off" : "on" }, on ? t("Switch off") : t("Switch on"));
  change.addEventListener("click", async () => {
    change.disabled = true;
    out.replaceChildren();
    try {
      const res = await api.adminSetOwnRules(token, !on);
      await done(tp("{0} lap was judged again.", "{0} laps were judged again.", res.changed));
    } catch (err) {
      change.disabled = false;
      out.appendChild(el("div", { class: "notice notice--error" }, err.message));
    }
  });
  return el("div", { class: "card", "data-own-rules-card": on ? "on" : "off" }, [
    el("h2", {}, t("Garage16's own track rules")),
    el("p", { class: "subtitle" }, t("Two measurements of our own: all four wheels off the track, and more than 2 m beyond the track edge. Switched off, a lap counts when LMU counted it and gave no track-limits points. What LMU itself reports always applies.")),
    el("div", { class: "inline-form" }, [
      el("span", { class: "tag" }, on ? t("Switched on") : t("Switched off")),
      el("span", {}, on ? tp("{0} lap would count in addition.", "{0} laps would count in addition.", state.laps) : tp("{0} lap would no longer count or wait for you.", "{0} laps would no longer count or wait for you.", state.laps)),
      change,
    ]),
    out,
  ]);
}

// V1.1.2: the time comes from the client; one that is no date must not stop the whole page
function startText(seconds) {
  const at = new Date((seconds || 0) * 1000);
  return seconds && !Number.isNaN(at.getTime()) ? formatDate(at.toISOString()) : "";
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
      el("span", { class: "tag" }, startText(s.started)),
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
      // V1.1.2: a waiting lap has more against it than its time; it is decided with its findings above it
      ["held", "pending"].includes(h.review_status) ? el("span", { class: "tag" }, t("waits for a decision, see the groups"))
        : el("button", { class: "btn btn--ghost", onclick: async () => { await api.adminReviewBatch(token, [h.id], "clear", "data hint checked"); await reload(); } }, t("Lap counts")),
    ]);
  });
  return el("div", { class: "card", "data-hints": "" }, [
    el("h2", {}, t("Lap times on whole seconds")),
    el("p", { class: "subtitle" }, t("The lap time is exactly whole seconds and the sectors add up to it exactly — possibly a fallback value, not a measurement. The laps keep counting until you decide.")),
    el("ul", { class: "review__findings" }, rows),
  ]);
}

// V1.1: waiting laps that only left the track and are no best of their driver. First a preview, then the click that
// takes exactly these laps out of the queue; the server never does it by itself.
export function cleanupCard(token, done) {
  const body = el("div");
  const show = (...nodes) => body.replaceChildren(...nodes.filter(Boolean));
  const fail = (err) => show(el("div", { class: "notice notice--error" }, err.message));

  async function preview() {
    let data;
    try {
      data = await api.adminReviewCleanup(token);
    } catch (err) {
      fail(err);
      return;
    }
    if (!data.count) {
      show(el("div", { class: "empty-state" }, t("No waiting lap fits this rule.")));
      return;
    }
    const n = data.lap_ids.length;
    const apply = el("button", { class: "btn", "data-cleanup": "apply" }, tp("Set {0} lap to not scored", "Set {0} laps to not scored", n));
    apply.addEventListener("click", async () => {
      apply.disabled = true;
      try {
        const res = await api.adminReviewCleanupApply(token, data.lap_ids);
        await done(tp("{0} lap is no longer in the queue.", "{0} laps are no longer in the queue.", res.done.length));
      } catch (err) {
        fail(err);
      }
    });
    show(
      el("p", { "data-cleanup-count": String(data.count) }, t("{0} of {1} waiting laps would leave the queue:", [data.count, data.waiting])),
      data.counting_now ? el("div", { class: "notice" }, tp("{0} of them counts provisionally today and will not count any more. A faster lap of the same driver stands.", "{0} of them count provisionally today and will not count any more. A faster lap of the same driver stands.", data.counting_now)) : null,
      el("ul", { class: "review__findings" }, data.laps.map((l) => el("li", { "data-cleanup-lap": String(l.id), title: l.track_name }, [
        `${l.driver_name || "?"}: ${trackLabel(l.track_name)} — ${l.car_model} — ${t("{0}, own best {1}", [formatLapTime(l.lap_time), formatLapTime(l.best_time)])} `,
        el("a", { href: link.analysis({ a: l.id }) }, t("Analyse")),
      ]))),
      n > data.laps.length ? el("div", { class: "subtitle" }, t("… and {0} more", [n - data.laps.length])) : null,
      el("div", { class: "inline-form", style: "margin-top:8px;" }, [
        apply,
        el("button", { class: "btn btn--ghost", onclick: () => show() }, t("Cancel")),
      ]),
    );
  }

  return el("div", { class: "card", "data-cleanup-card": "" }, [
    el("h2", {}, t("Tidy up the queue")),
    el("p", { class: "subtitle" }, t("Laps that only left the track and are slower than the driver's own best in the same car and class do not need a decision. Laps with a suspicion (time, copy, car data) always stay. You see the laps first; nothing changes until you confirm.")),
    el("button", { class: "btn btn--ghost", "data-cleanup": "preview", onclick: preview }, t("Show these laps")),
    body,
  ]);
}

export async function renderReviewGroups(token, onCleanup = () => {}) {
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
    const own = token === ADMIN_SESSION;      // V1.2.1.1: the settings are the head admin's
    if (data.own_rules && !own) {
      wrap.appendChild(ownRulesCard(token, data.own_rules, async (message) => {
        await reload();
        wrap.prepend(el("div", { class: "notice", "data-own-rules-done": "" }, message));
        await onCleanup();
      }));
    }
    if (!own) wrap.appendChild(settingsCard(token, data.auto_release, reload));
    if (data.auto_released && data.auto_released.length) {
      wrap.appendChild(el("div", { class: "notice" }, t("{0} laps were released automatically just now.", [data.auto_released.length])));
    }
    if (!own) wrap.appendChild(cleanupCard(token, async (message) => {
      await reload();
      wrap.prepend(el("div", { class: "notice", "data-cleanup-done": "" }, message));
      await onCleanup();
    }));
    if (data.data_hints && data.data_hints.length) wrap.appendChild(hintsCard(token, data.data_hints, reload));
    wrap.appendChild(el("h2", {}, t("Waiting laps by session and place")));
    if (!data.groups.length) wrap.appendChild(el("div", { class: "empty-state" }, t("Nothing to review.")));
    data.groups.forEach((g) => wrap.appendChild(groupCard(token, g, reload)));
  }
  await reload();
  return wrap;
}
