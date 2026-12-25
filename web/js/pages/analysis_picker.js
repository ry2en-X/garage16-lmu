// pages/analysis_picker.js — choose a lap to analyse or compare against.
//
// Three ways, as tabs:
//   - Leaderboard: any row of the class or exact-car leaderboard at this track,
//     e.g. the number one (leaderboard rows carry the id of the ranked lap)
//   - My laps:     my own laps (valid and invalid) at this track
//   - Driver:      find a driver (core/driver_search.js), then pick one of their valid laps
//
// `context` says what the lap has to match: { track, carClass, carModel }. Without a
// track (picking the very first lap) only "My laps" is offered, across all tracks.

import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { el, formatDate, formatLapTime } from "../core/format.js";
import { isBasicLap } from "../analysis/model.js";

import { t, tp } from "../core/i18n.js";
import { trackLabel } from "../core/tracks.js";
import { createFilterBar } from "../core/lap_filters.js";
import { createDriverSearch } from "../core/driver_search.js";
import { lapCounts, lapState, lapTimeCell, readValidity, validityFilter, validityParam } from "../core/lap_mark.js";

export const PICKER_PAGE = 100;
// Marks laps from clients older than 0.9.0 (fewer channels) next to the lap time.
function basicTag(item) {
  return isBasicLap(item)
    ? el("span", { class: "tag tag--basic", title: t("Recorded by a client older than 0.9.0 — only the basic channels") }, t("basic data"))
    : null;
}

// The car MODEL (the livery name is in the tooltip); the fastest counting lap of the list
// is marked; a click anywhere on the row selects it (the button stays, for keyboards).
function lapRow(lap, { onPick, excludeId, bestId }) {
  const disabled = excludeId != null && lap.id === excludeId;
  const row = el("tr", { class: `picker__row${disabled ? " picker__row--off" : ""}${lap.id === bestId ? " picker__row--best" : ""}` }, [
    el("td", { title: lap.car_name || "" }, lap.car_model || lap.car_name || ""),
    el("td", {}, `#${lap.lap_number}`),
    el("td", {}, [lapTimeCell(lap), lap.id === bestId ? el("span", { class: "tag tag--gold picker__best" }, t("best")) : null]),
    el("td", {}, [lapState(lap) ? null : el("span", { class: "tag tag--valid" }, t("valid")), " ", basicTag(lap)]),
    el("td", { class: "picker__when" }, formatDate(lap.uploaded_at)),
    el("td", {}, el("button", { class: "btn btn--ghost", disabled: disabled ? "disabled" : null, onclick: (event) => { event.stopPropagation(); onPick(lap.id); } }, disabled ? t("Already chosen") : t("Select"))),
  ]);
  if (!disabled) row.addEventListener("click", () => onPick(lap.id));
  return row;
}

function oneTable(laps, options) {
  const valid = laps.filter((l) => lapCounts(l) && l.lap_time > 0);
  const best = valid.length ? valid.reduce((a, b) => (b.lap_time < a.lap_time ? b : a)) : null;
  const head = [t("Car"), t("Lap"), t("Time"), "", t("Set"), ""];
  return el("table", { class: "timing-table picker__table" }, [
    el("thead", {}, el("tr", {}, head.map((h, i) => el("th", { class: i === 4 ? "picker__when" : null }, h)))),
    el("tbody", {}, laps.map((lap) => lapRow(lap, { ...options, bestId: best ? best.id : null }))),
  ]);
}

// The "basic data" explanation, only when such a lap is in the list.
function basicLegend(laps) {
  if (!laps.some((lap) => isBasicLap(lap))) return null;
  return el("div", { class: "subtitle", style: "margin:0 0 12px;" }, [
    el("span", { class: "tag tag--basic" }, t("basic data")),
    t(" = recorded with a client older than 0.9.0: it can still be compared, but only on the basic channels (no suspension, tyre forces, G-forces or TC/ABS)."),
  ]);
}

// V1.0.6 WP-3: a lap list that grows. append(laps) adds laps (never one twice, by id) to the groups already
// there — a group that is open stays open, the choice stays where it is — and the group's table is drawn
// again so the best lap is marked among all laps loaded.
function growingLapList({ showTrack, onPick, excludeId }) {
  const root = el("div", { class: "picker__laps" });
  const legend = el("div");
  const body = el("div");
  root.append(legend, body);
  const seen = new Set();
  const all = [];
  const groups = new Map();         // track -> { laps, details, meta, host }
  let single = null;                // without tracks: { laps, host }
  const options = { onPick, excludeId };
  const empty = el("div", { class: "empty-state" }, t("No laps found here."));
  const best = (laps) => laps.filter((l) => lapCounts(l) && l.lap_time > 0).reduce((a, b) => (!a || b.lap_time < a.lap_time ? b : a), null);

  function drawGroup(g) {
    const top = best(g.laps);
    g.meta.textContent = `${tp("{0} lap", "{0} laps", g.laps.length, [g.laps.length])}${top ? ` · ${t("best")} ${formatLapTime(top.lap_time)}` : ""}`;
    g.host.replaceChildren(oneTable(g.laps, options));
  }

  function append(laps) {
    const fresh = laps.filter((l) => !seen.has(l.id));
    for (const l of fresh) { seen.add(l.id); all.push(l); }
    if (!all.length) { body.replaceChildren(empty); legend.replaceChildren(); return 0; }
    if (empty.parentNode === body) body.replaceChildren();
    if (showTrack) {
      const touched = new Set();
      for (const lap of fresh) {
        let g = groups.get(lap.track_name);
        if (!g) {
          const meta = el("span", { class: "subtitle picker__group-meta" });
          const host = el("div");
          const details = el("details", { class: "picker__group", "data-track": lap.track_name }, [
            el("summary", {}, [el("strong", {}, trackLabel(lap.track_name)), meta]), host]);
          if (!groups.size) details.open = true;
          g = { laps: [], details, meta, host };
          groups.set(lap.track_name, g);
          body.appendChild(details);
        }
        g.laps.push(lap);
        touched.add(g);
      }
      touched.forEach(drawGroup);
    } else {
      if (!single) { single = { laps: [], host: el("div") }; body.appendChild(single.host); }
      single.laps.push(...fresh);
      single.host.replaceChildren(oneTable(single.laps, options));
    }
    legend.replaceChildren(...[basicLegend(all)].filter(Boolean));
    return fresh.length;
  }
  return { root, append, count: () => all.length };
}

// "Load older" below a growing list. fetchPage(offset) -> { laps, hasMore }. One request at a time (a second
// click does nothing); reset() starts again for another filter and drops the answer of a request still running.
function pagedLaps(host, { fetchPage, label, view }) {
  const footer = el("div", { class: "picker__more" });
  host.append(view.root, footer);
  let offset = 0;
  let loading = false;
  let more = false;
  let token = 0;
  let error = null;

  const draw = () => {
    footer.innerHTML = "";
    if (error) footer.appendChild(el("div", { class: "notice notice--error" }, error));
    if (!view.count()) {
      if (loading) footer.appendChild(el("div", { class: "notice" }, t("Loading…")));
      return;
    }
    footer.appendChild(el("span", { class: "subtitle" }, tp("{0} lap loaded", "{0} laps loaded", view.count())));
    if (more) {
      const button = el("button", { type: "button", class: "btn btn--ghost", "data-more": "laps", ...(loading ? { disabled: "disabled" } : {}) }, loading ? t("Loading…") : label);
      button.addEventListener("click", () => load());
      footer.appendChild(button);
    } else if (view.count() && !loading && !error) {
      footer.appendChild(el("span", { class: "subtitle", "data-all-loaded": "1" }, t("All loaded")));
    }
  };

  async function load() {
    if (loading) return;
    const mine = ++token;
    loading = true;
    error = null;
    draw();
    try {
      const page = await fetchPage(offset);
      if (mine !== token) return;
      offset += page.laps.length;
      more = page.hasMore;
      view.append(page.laps);
    } catch (err) {
      if (mine !== token) return;
      error = err.message;
    }
    loading = false;
    draw();
  }
  // another filter: the list is emptied by the caller (a new view); an answer still on its way is dropped
  // the first block was drawn by the caller: go on from there
  function setStart(count, hasMore) { offset = count; more = hasMore; draw(); }
  function restart() { token += 1; loading = false; offset = 0; more = false; error = null; return load(); }
  return { load, restart, draw, setStart };
}

export function renderLapPicker(container, { title, context = {}, excludeId, onPick }) {
  const session = store.getSession() || {};
  const box = el("div", { class: "card picker" });
  box.appendChild(el("h2", {}, title));
  const tabBar = el("div", { class: "inline-form picker__tabs" });
  const body = el("div", { class: "picker__body" });
  box.appendChild(tabBar);
  box.appendChild(body);
  container.appendChild(box);

  const hasTrack = !!context.track;
  const tabs = [];
  if (hasTrack) tabs.push(["leaderboard", t("Leaderboard")]);
  tabs.push(["mine", t("My laps")]);
  if (hasTrack) tabs.push(["driver", t("Another driver")]);

  const buttons = {};
  for (const [id, label] of tabs) {
    buttons[id] = el("button", { class: "btn btn--ghost", onclick: () => show(id) }, label);
    tabBar.appendChild(buttons[id]);
  }
  if (tabs.length === 1) tabBar.style.display = "none";   // V0.9.6: one tab is no choice

  const notice = (message, error = false) => el("div", { class: `notice${error ? " notice--error" : ""}` }, message);

  async function showLeaderboard() {
    const controls = el("div", { class: "inline-form section" });
    const modeSelect = el("select", { id: "pickMode" }, [
      el("option", { value: "class" }, t("Whole class")),
      context.carModel ? el("option", { value: "car" }, t("Exact car — {0}", [context.carModel])) : null,
    ]);
    const classSelect = el("select", { id: "pickClass" });
    controls.appendChild(el("div", { class: "field" }, [el("label", { for: "pickMode" }, t("Ranking")), modeSelect]));
    const classField = el("div", { class: "field" }, [el("label", { for: "pickClass" }, t("Class")), classSelect]);
    controls.appendChild(classField);
    body.appendChild(controls);
    const list = el("div");
    body.appendChild(list);

    let options = [];
    try {
      options = await api.catalogClassOptions(context.track);
    } catch (err) {
      list.appendChild(notice(err.message, true));
      return;
    }
    for (const o of options) {
      classSelect.appendChild(el("option", { value: o.name }, `${o.name} · ${tp("{0} lap", "{0} laps", o.lap_count)}`));
    }
    const preferred = options.find((o) => o.name === context.carClass && o.lap_count > 0) || options.find((o) => o.lap_count > 0);
    if (preferred) classSelect.value = preferred.name;
    // With an exact car known, that board is the more useful default.
    if (context.carModel) modeSelect.value = "car";

    async function load() {
      classField.style.display = modeSelect.value === "class" ? "" : "none";
      list.innerHTML = "";
      list.appendChild(notice(t("Loading…")));
      try {
        const entries = modeSelect.value === "car"
          ? await api.carLeaderboard(context.track, context.carModel, 30)
          : await api.classLeaderboard(context.track, classSelect.value, 30);
        list.innerHTML = "";
        if (!entries.length) {
          list.appendChild(el("div", { class: "empty-state" }, t("No valid laps on this leaderboard yet.")));
          return;
        }
        const leader = entries[0].lap_time;
        const legend = basicLegend(entries);
        if (legend) list.appendChild(legend);
        list.appendChild(
          el("table", { class: "timing-table" }, [
            el("thead", {}, el("tr", {}, ["#", t("Driver"), t("Lap"), t("Gap"), ""].map((h) => el("th", {}, h)))),
            el("tbody", {}, entries.map((entry, i) => {
              const gap = entry.lap_time - leader;
              const unusable = entry.lap_id == null || entry.lap_id === excludeId;
              return el("tr", {}, [
                el("td", {}, el("span", { class: `pos-badge ${i === 0 ? "p1" : ""}` }, String(i + 1))),
                el("td", {}, entry.driver_name),
                el("td", {}, [el("span", { class: "lap-time" }, formatLapTime(entry.lap_time)), " ", basicTag(entry)]),
                el("td", {}, gap > 0 ? `+${gap.toFixed(3)}` : "—"),
                el("td", {}, el("button", {
                  class: "btn btn--ghost", disabled: unusable ? "disabled" : null,
                  onclick: () => onPick(entry.lap_id),
                }, entry.lap_id === excludeId ? t("Already chosen") : t("Select"))),
              ]);
            })),
          ])
        );
      } catch (err) {
        list.innerHTML = "";
        list.appendChild(notice(err.message, true));
      }
    }
    modeSelect.addEventListener("change", load);
    classSelect.addEventListener("change", load);
    await load();
  }

  async function showMine() {
    const ownDriver = hasTrack && session.driverId != null;
    // V1.1: a link from "Driven laps" names the track (?track=)
    const state = { track: hasTrack ? "" : new URLSearchParams(window.location.search).get("track") || "", car: "" };
    const filterSlot = el("div");
    const host = el("div");
    // V1.1: all / only valid / only invalid, in the address (?validity=)
    let validity = readValidity();
    body.append(validityFilter(validity, (next) => { validity = next; fresh(); }), filterSlot, host);
    const fetchPage = async (offset) => {
      if (ownDriver) {
        const data = await api.analysisDriverLaps(session.driverId, { trackName: context.track, carModel: state.car || undefined, limit: PICKER_PAGE, offset, validity: validityParam(validity) });
        return { laps: data.laps, hasMore: !!data.has_more };
      }
      const rows = await api.myLaps({ trackName: state.track || undefined, exact: !!state.track, carModel: state.car || undefined, limit: PICKER_PAGE + 1, offset, validity: validityParam(validity) });
      return { laps: rows.slice(0, PICKER_PAGE), hasMore: rows.length > PICKER_PAGE };
    };
    const label = ownDriver ? t("Load more laps") : t("Load older");
    const fresh = () => {
      host.innerHTML = "";
      const pager = pagedLaps(host, { fetchPage, label, view: growingLapList({ showTrack: !hasTrack, onPick, excludeId }) });
      return pager.restart();
    };
    // what you have driven (all laps, however old) for the filters — asked at the same time as the first block
    // of laps, not before it; an older server has no such answer and the list works without the filters
    api.myLapFacets().then((answer) => {
      const facets = (answer && answer.facets) || [];
      const forTrack = hasTrack ? facets.filter((f) => f.track_name === context.track) : facets;
      if (forTrack.length) filterSlot.appendChild(createFilterBar({ facets: forTrack, state, useTrack: !hasTrack, onChange: () => { fresh(); } }));
    }).catch(() => {});
    await fresh();
  }

  async function showDriver() {
    // V1.0.9: the driver search; a typed exact name and "Find laps" work as before
    const search = createDriverSearch({
      id: "pickDriverName", label: t("Driver name"),
      onPick: (hit) => showDrivers([{ driver_id: hit.driver_id }]),
      onSubmit: () => run(),
    });
    const input = search.input;
    const go = el("button", { class: "btn" }, t("Find laps"));
    body.appendChild(el("div", { class: "inline-form section" }, [search.root, go]));
    const results = el("div");
    body.appendChild(results);
    let asked = 0;   // a newer choice drops the answer of an older one

    async function showDrivers(matches, mine = ++asked) {
      results.innerHTML = "";
      results.appendChild(notice(t("Looking up…")));
      try {
        const found = [];
        for (const match of matches) found.push([match, await api.analysisDriverLaps(match.driver_id, { trackName: context.track, limit: 50 })]);
        if (mine !== asked) return;
        results.innerHTML = "";
        for (const [match, data] of found) {
          results.appendChild(el("h2", {}, data.driver_name));
          const view = growingLapList({ showTrack: false, onPick, excludeId });
          const section = el("div");
          results.appendChild(section);
          view.append(data.laps);
          const pager = pagedLaps(section, {
            view, label: t("Load more laps"),
            fetchPage: async (offset) => {
              const next = await api.analysisDriverLaps(match.driver_id, { trackName: context.track, limit: 50, offset });
              return { laps: next.laps, hasMore: !!next.has_more };
            },
          });
          pager.setStart(data.laps.length, !!data.has_more);
        }
      } catch (err) {
        if (mine !== asked) return;
        results.innerHTML = "";
        results.appendChild(notice(err.message, true));
      }
    }

    async function run() {
      const name = input.value.trim();
      if (!name) return;
      const mine = ++asked;
      results.innerHTML = "";
      results.appendChild(notice(t("Looking up…")));
      try {
        const matches = await api.lookupDriverByName(name);
        if (mine !== asked) return;
        if (!matches.length) {
          results.innerHTML = "";
          results.appendChild(notice(t("No driver called \"{0}\" (the name has to match exactly, capitalisation aside).", [name])));
          return;
        }
        await showDrivers(matches, mine);
      } catch (err) {
        if (mine !== asked) return;
        results.innerHTML = "";
        results.appendChild(notice(err.message, true));
      }
    }
    go.addEventListener("click", run);
  }

  function show(id) {
    for (const [tabId] of tabs) buttons[tabId].classList.toggle("active", tabId === id);
    body.innerHTML = "";
    if (id === "leaderboard") return showLeaderboard();
    if (id === "driver") return showDriver();
    return showMine();
  }

  // a linked filter (?validity=) is about your own laps
  show(validityParam(readValidity()) ? "mine" : tabs[0][0]);
  return box;
}
