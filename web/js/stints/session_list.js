// stints/session_list.js — V1.0.6 WP-3: the Stint Analyzer's session list.
//
//   * compact rows (one line each, like "My Sessions" on the dashboard) instead of one large card per session
//   * a badge for the kind of session (practice / qualifying / race — the race stands out)
//   * filters by track, car and kind, applied by the SERVER, so they reach sessions of any age
//   * "Load older": the next older block of sessions (before_id = next_before_id of the last answer); at the
//     end "All loaded". A session is never cut at a block border or shown twice (server: stints.py _slim_page,
//     and every session is listed once by its key lap here)
//   * a click while a block is loading does nothing; changing a filter while a request runs drops that
//     request's answer (the newest request wins)
//
// An old server (no has_more in the answer) gets the list as before: no filters, no "Load older".

import { api } from "../core/api.js";
import { el, formatLapTime } from "../core/format.js";
import { locale, t, tp } from "../core/i18n.js";
import { link } from "../core/link.js";
import { createFilterBar, kindBadge, sessionKind } from "../core/lap_filters.js";
import { trackLabel } from "../core/tracks.js";
import { validityFilter, validityParam } from "../core/lap_mark.js";
import { shortDate } from "../pages/dashboard_sessions.js";
import { dash, slopeText } from "./ui.js";

export const PAGE_SIZE = 20;

const num = (v) => typeof v === "number" && Number.isFinite(v);
// V1.0.6 WP-11 (A13): in the language of the page, not of the browser ("10:48 AM" on a German page)
export const timeOf = (unix) => (num(unix) ? new Date(unix * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }) : "");

function figure(label, value, col) {
  return el("span", { class: "session__fig", "data-col": col }, [el("small", {}, label), value]);
}

function trendNode(session) {
  const tr = session.trend;
  const out = el("span", { class: "slist__trend" });
  if (!tr) out.appendChild(el("span", { class: "subtitle" }, dash));
  else out.appendChild(slopeText({ slope: tr.per_lap, ci: tr.ci, significant: tr.significant }, { perLap: true }));
  return out;
}

// One compact row. The whole title is the link; "Open" repeats it for those who look for a button.
export function sessionRow(session, { driverId, own, validity }) {
  const wanted = validityParam(validity);
  const href = link.stints({ lap: session.key_lap_id, driver: own ? null : driverId, validity: wanted });
  const c = session.consistency || {};
  const badge = kindBadge(session.session_type);
  const laps = Array.isArray(session.laps) ? session.laps.length : 0;
  return el("div", { class: `session slist__row${sessionKind(session.session_type) === "race" ? " slist__row--race" : ""}`, "data-key": String(session.key_lap_id) }, [
    el("div", { class: "session__summary" }, [
      el("div", { class: "session__what" }, [
        el("a", { class: "slist__title", href }, el("strong", {}, trackLabel(session.track_name) || dash)),
        el("span", { class: "session__car", title: session.car_model || "" }, session.car_model || dash),
        el("span", { class: "session__when" }, `${shortDate(session.started)} ${timeOf(session.started)}`.trim()),
        badge,
      ]),
      el("div", { class: "session__figures" }, [
        // V1.1: under the filter the server sends only the matching laps; lap_count is the whole session
        figure(t("Laps"), wanted && session.lap_count != null ? t("{0} of {1}", [laps, session.lap_count]) : String(laps), "laps"),
        figure(t("Best"), el("span", { class: "lap-time" }, num(c.best) ? formatLapTime(c.best) : dash), "best"),
        figure(t("Median"), num(c.median) ? formatLapTime(c.median) : dash, "median"),
        figure(t("Trend"), trendNode(session), "trend"),
      ]),
      el("div", { class: "session__links" }, [el("a", { class: "small-link", href }, t("Open"))]),
    ]),
  ]);
}

// host: where the list goes; first: the answer of the first request (page one, with facets when the server has them)
export function mountSessionList(host, { first, driverId, validity = "all" }) {
  const own = !!first.own;
  const paged = "has_more" in first;          // an old server answers without it
  const state = { track: "", car: "", kind: "", hasMore: !!first.has_more, nextBefore: first.next_before_id || null,
    loading: false, token: 0, seen: new Set(), count: 0, filtered: !!validityParam(validity), error: null, validity };

  const list = el("div", { class: "sessions slist" });
  const footer = el("div", { class: "sessions__more slist__footer" });
  const status = el("div", { class: "slist__status" });

  const addPage = (page) => {
    for (const session of page.sessions || []) {
      if (state.seen.has(session.key_lap_id)) continue;     // never twice (a double click, a block that overlaps)
      state.seen.add(session.key_lap_id);
      state.count += 1;
      list.appendChild(sessionRow(session, { driverId: page.driver_id ?? driverId, own, validity: state.validity }));
    }
    state.hasMore = !!page.has_more;
    state.nextBefore = page.next_before_id || null;
  };

  const drawFooter = () => {
    footer.innerHTML = "";
    status.innerHTML = "";
    if (state.error) status.appendChild(el("div", { class: "notice notice--error" }, state.error));
    if (!state.count && !state.loading && !state.error) {
      status.appendChild(el("div", { class: "empty-state" }, state.filtered ? t("No sessions match this filter.") : t("No laps uploaded yet — drive a few laps with the Garage16 client.")));
    }
    if (state.loading && !state.count) status.appendChild(el("div", { class: "notice" }, t("Loading …")));
    if (!state.count) return;
    footer.appendChild(el("span", { class: "subtitle" }, tp("{0} session loaded", "{0} sessions loaded", state.count)));
    if (!paged) {
      if (first.total > state.count) footer.appendChild(el("span", { class: "subtitle" }, t("Showing your {0} most recent sessions of {1}.", [state.count, first.total])));
      return;
    }
    if (state.hasMore) {
      const more = el("button", { type: "button", class: "btn btn--ghost", "data-more": "older", ...(state.loading ? { disabled: "disabled" } : {}) }, state.loading ? t("Loading …") : t("Load older"));
      more.addEventListener("click", () => load(false));
      footer.appendChild(more);
    } else if (!state.loading) {
      footer.appendChild(el("span", { class: "subtitle", "data-all-loaded": "1" }, t("All loaded")));
    }
  };

  // reset = a new filter: start again from the newest block; otherwise the next older block
  async function load(reset) {
    if (state.loading && !reset) return;                    // a second click while a block is on its way
    if (!reset && !(state.hasMore && state.nextBefore)) return;
    const mine = ++state.token;                             // the newest request is the only one that counts
    state.loading = true;
    state.error = null;
    if (reset) { list.innerHTML = ""; state.seen = new Set(); state.count = 0; state.hasMore = false; state.nextBefore = null; }
    drawFooter();
    try {
      const page = await api.stintSessions({
        driverId: own ? undefined : driverId, limit: PAGE_SIZE,
        trackName: state.track || undefined, carModel: state.car || undefined, sessionKind: state.kind || undefined,
        beforeId: reset ? undefined : state.nextBefore, validity: validityParam(state.validity),
      });
      if (mine !== state.token) return;                     // the filter changed meanwhile: this answer is old
      addPage(page);
    } catch (err) {
      if (mine !== state.token) return;
      state.error = err.message;
    }
    state.loading = false;
    drawFooter();
    await onwards();
  }

  // V1.1: a block without a matching session is not the end — go on to the older ones
  function onwards() {
    return validityParam(state.validity) && !state.count && state.hasMore && !state.error ? load(false) : null;
  }

  if (paged && Array.isArray(first.facets) && first.facets.length) {
    host.appendChild(createFilterBar({
      facets: first.facets, state, useKind: true,
      onChange: () => { state.filtered = !!(state.track || state.car || state.kind || validityParam(state.validity)); load(true); },
    }));
  }
  if (own && paged) {
    host.appendChild(validityFilter(state.validity, (next) => {
      state.validity = next;
      state.filtered = !!(state.track || state.car || state.kind || validityParam(next));
      load(true);
    }));
  }
  host.append(list, status, footer);
  addPage(first);
  drawFooter();
  onwards();
  return { state, load };
}
