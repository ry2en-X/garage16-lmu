// pages/leaderboard.js — public, no auth. Two views:
//   - Class: GET /leaderboard/class/{track}/{car_class} — main leaderboard,
//     every car within a class (e.g. all Hypercars) competes together.
//   - Car: GET /leaderboard/car/{track}/{car_model} — sub-leaderboard,
//     one exact car model, ignoring team/livery/car number.
//
// The track picker is a searchable venue list with all layouts (see below).
//
// Nothing to click before you see a table — the busiest track and its busiest class are
// chosen and shown right away, every change of track / layout / class / car reloads the table at
// once (no "Search" button), the choice is kept in the address (#/leaderboard?track=..&class=..)
// so a link opens the same table, and the table shows each driver's gap to P1.
//
// Track/class/car are now dropdowns fed by the catalog endpoints
// (real values discovered from actual uploads — see
// server/api/v1/leaderboard.py) instead of free-text fields where a
// typo or the wrong internal name (LMU reports the Hypercar class as "Hyper";
// since V0.8.9 the server stores the readable name "Hypercar") silently returned an empty board.

import { api } from "../core/api.js";
import { el, formatLapTime, formatDate } from "../core/format.js";
import { loadError } from "../core/load_error.js";

import { t, tp } from "../core/i18n.js";
import { link } from "../core/link.js";
import { classDot } from "../core/class_mark.js";
import { copyLinkButton } from "../core/copy_link.js";
import { routeQuery, setAddress, setTitle } from "../core/router.js";
import { store } from "../core/state.js";
import { layoutOptionLabel, trackDisplay } from "../core/tracks.js";
import { hotlapPercent, loadReferences, patchText, percentText, referenceTime, sourceNote } from "../core/references.js";
export async function renderLeaderboard(container) {
  container.appendChild(el("h1", {}, t("Leaderboard")));
  container.appendChild(el("p", { class: "subtitle" }, t("Each driver's best valid lap, fastest first.")));

  let mode = "class"; // "class" | "car"

  const modeToggle = el("div", { class: "inline-form" }, [
    el("button", { class: "btn btn--ghost", id: "modeClassBtn" }, t("By class")),
    el("button", { class: "btn btn--ghost", id: "modeCarBtn" }, t("By exact car")),
  ]);
  container.appendChild(modeToggle);

  // Search-first track picker. Every track is listed (also ones nobody
  // has driven yet), grouped by venue with ALL its layouts, and every class is
  // offered — nothing has to be entered by an admin; new tracks/layouts/classes
  // appear by themselves once LMU sends them (see server/catalog/catalog.py).
  const form = el("div", { class: "inline-form section" });

  const trackSearch = el("input", { id: "trackSearch", type: "search", placeholder: t("Search a track, e.g. Fuji, Le Mans, Spa…"), autocomplete: "off" });
  const searchField = el("div", { class: "field" }, [el("label", { for: "trackSearch" }, t("Find a track")), trackSearch]);

  const venueSelect = el("select", { id: "venueSelect" }, [el("option", { value: "" }, t("Loading tracks…"))]);
  const venueField = el("div", { class: "field" }, [el("label", { for: "venueSelect" }, t("Track")), venueSelect]);

  const layoutSelect = el("select", { id: "layoutSelect" });
  const layoutField = el("div", { class: "field", style: "display:none;" }, [el("label", { for: "layoutSelect" }, t("Layout")), layoutSelect]);

  const classSelect = el("select", { id: "classSelect" }, [el("option", { value: "" }, t("Pick a track first"))]);
  const classField = el("div", { class: "field" }, [el("label", { for: "classSelect" }, t("Class")), classSelect]);

  const carSelect = el("select", { id: "carSelect" }, [el("option", { value: "" }, t("Pick a track first"))]);
  const carField = el("div", { class: "field", style: "display:none;" }, [el("label", { for: "carSelect" }, t("Car")), carSelect]);

  [searchField, venueField, layoutField, classField, carField].forEach((node) => form.appendChild(node));

  // V1.0.5 WP-E: period and "only my team" (the team box only for a signed-in driver who is in a team);
  // both live in the address (?days=30&team=3) so a link opens the same table
  const periodSelect = el("select", { id: "periodSelect" }, [
    el("option", { value: "" }, t("All time")),
    el("option", { value: "30" }, t("Last 30 days")),
    el("option", { value: "7" }, t("Last 7 days")),
  ]);
  const periodField = el("div", { class: "field" }, [el("label", { for: "periodSelect" }, t("Period")), periodSelect]);
  const teamSelect = el("select", { id: "teamSelect" }, [el("option", { value: "" }, t("All drivers"))]);
  const teamField = el("div", { class: "field", style: "display:none;" }, [el("label", { for: "teamSelect" }, t("Drivers")), teamSelect]);
  // V1.0.6 WP-4: the filters in one box that folds away (open on a wide screen, closed on a phone, where they
  // filled the first screen); the closed box says which choices are active
  const filterSummary = el("span", { class: "board-filterbox__active" });
  const filterBox = el("details", { class: "board-filterbox", id: "boardFilters" }, [
    el("summary", {}, [el("span", { class: "board-filterbox__title" }, t("Filters")), " ", filterSummary]),
    form,
    el("div", { class: "board-filters" }, [periodField, teamField]),
  ]);
  if (!isNarrowScreen()) filterBox.open = true;
  container.appendChild(filterBox);

  const hintBox = el("div");
  container.appendChild(hintBox);
  const resultsBox = el("div");
  container.appendChild(resultsBox);

  let venues = [];
  let currentTrack = ""; // the exact track string LMU sent for the chosen layout
  // what the address asks for (a shared link), used once
  const wanted = (() => {
    const q = routeQuery();   // /leaderboard/<track>/<class or car> (core/routes.js)
    return { track: q.get("track"), cls: currentClassName(q.get("class")), car: q.get("car"), days: q.get("days"), team: q.get("team") };
  })();
  let firstLoad = true;
  let days = ["7", "30"].includes(wanted.days) ? Number(wanted.days) : 0;   // 0 = all time
  periodSelect.value = days ? String(days) : "";
  let teamId = null;   // the team whose drivers only are shown (one of mine)
  const filters = () => ({ days: days || undefined, teamId: teamId || undefined });

  // my teams, for the "only my team" choice — signed-in drivers only; a failure just leaves the choice away
  async function loadMyTeams() {
    if (!store.isSignedIn()) return;
    try {
      const teams = await api.myTeams();
      if (!Array.isArray(teams) || !teams.length) return;
      teams.forEach((team) => teamSelect.appendChild(el("option", { value: String(team.id) },
        teams.length === 1 ? t("Only my team ({0})", [team.name]) : t("Only {0}", [team.name]))));
      teamField.style.display = "";
      if (wanted.team && teams.some((team) => String(team.id) === wanted.team)) {
        teamSelect.value = wanted.team;
        teamId = Number(wanted.team);
      }
    } catch {
      // the filter is optional
    }
  }

  function lapsLabel(n) {
    return n ? tp("{0} lap", "{0} laps", n) : t("no laps yet");
  }

  function fillSelect(select, values, placeholder) {
    select.innerHTML = "";
    if (!values.length) {
      select.appendChild(el("option", { value: "" }, placeholder));
      select.disabled = true;
      return;
    }
    select.disabled = false;
    select.appendChild(el("option", { value: "" }, t("Choose…")));
    values.forEach((v) => select.appendChild(el("option", { value: v }, v)));
  }

  // the options of `items` that pass `driven` as they are, the rest in an <optgroup> "no laps yet"
  function appendGrouped(select, items, driven, option) {
    const rest = items.filter((i) => !driven(i));
    items.filter(driven).forEach((i) => select.appendChild(option(i)));
    if (rest.length) select.appendChild(el("optgroup", { label: t("No laps yet") }, rest.map(option)));
  }

  function fillClassOptions(allOptions) {
    // V1.0.6 WP-4: a class nobody has driven here is not offered at all (before: in a "No laps yet" group)
    const options = withLaps(allOptions);
    if (!options.length) {
      fillSelect(classSelect, [], t("No classes with laps yet"));
      return;
    }
    classSelect.innerHTML = "";
    classSelect.disabled = false;
    classSelect.appendChild(el("option", { value: "" }, t("Choose…")));
    options.forEach((o) => classSelect.appendChild(el("option", { value: o.name }, `${o.name} · ${lapsLabel(o.lap_count)}`)));
    // The class asked for in the address, else the one with the most laps
    const busiest = [...options].sort((a, b) => b.lap_count - a.lap_count)[0];
    const fromUrl = firstLoad && wanted.cls && options.some((o) => o.name === wanted.cls) ? wanted.cls : null;
    if (fromUrl || busiest) classSelect.value = fromUrl || busiest.name;
  }

  // V1.0.5 WP-E: the combination with the most drivers (then laps) of the last 30 days — the table that
  // has something to compare; where the server has no such answer: the venue of the newest lap, as before
  async function startVenue() {
    try {
      const best = await api.defaultLeaderboard(30);
      if (best && best.track_name) {
        const venue = venues.find((v) => v.layouts.some((l) => l.track_name === best.track_name));
        if (venue) {
          wanted.track = best.track_name;   // its layout is the one shown first
          if (!wanted.cls && best.car_class) wanted.cls = best.car_class;
          return venue;
        }
      }
    } catch {
      // an older server: the fallback below
    }
    try {
      const entries = await api.recentActivity(1);
      const track = entries && entries[0] && entries[0].track_name;
      if (!track) return null;
      const venue = venues.find((v) => v.layouts.some((l) => l.track_name === track));
      if (venue) wanted.track = track;
      return venue || null;
    } catch {
      return null;
    }
  }

  async function loadVenues(q) {
    const previous = venueSelect.value;
    try {
      venues = await api.catalogVenues(q);
    } catch (err) {
      venues = [];
      venueSelect.innerHTML = "";
      venueSelect.appendChild(el("option", { value: "" }, t("Couldn't load tracks")));
      resultsBox.innerHTML = "";
      resultsBox.appendChild(loadError(err, () => loadVenues(q)));
      return;
    }
    venueSelect.innerHTML = "";
    if (!venues.length) {
      venueSelect.appendChild(el("option", { value: "" }, q ? t("No track matches \"{0}\"", [q]) : t("No tracks yet")));
      venueSelect.disabled = true;
      await onVenueChange();
      return;
    }
    venueSelect.disabled = false;
    venueSelect.appendChild(el("option", { value: "" }, t("Choose a track…")));
    // Tracks with laps first; the ones nobody has driven yet in their own group at the end
    appendGrouped(venueSelect, venues, (v) => v.lap_count > 0, (v) => el("option", { value: v.venue }, `${v.venue} · ${lapsLabel(v.lap_count)}`));
    const urlVenue = firstLoad && wanted.track ? venues.find((v) => v.layouts.some((l) => l.track_name === wanted.track)) : null;
    if (previous && venues.some((v) => v.venue === previous)) {
      venueSelect.value = previous;
    } else if (q && venues.length === 1) {
      venueSelect.value = venues[0].venue; // one match: no need to make the user click it
    } else if (!q && urlVenue) {
      venueSelect.value = urlVenue.venue;          // A shared link
    } else if (!q && !previous) {
      // Start with the busiest combination of the last 30 days (else the busiest track) instead of an empty page
      const recent = firstLoad ? await startVenue() : null;
      const busiest = [...venues].filter((v) => v.lap_count > 0).sort((a, b) => b.lap_count - a.lap_count)[0];
      const start = recent || busiest;
      if (start) venueSelect.value = start.venue;
    }
    await onVenueChange();
  }

  async function onVenueChange() {
    hintBox.innerHTML = "";
    const venue = venues.find((v) => v.venue === venueSelect.value);
    layoutField.style.display = "none";
    currentTrack = "";
    if (!venue) {
      fillSelect(classSelect, [], t("Pick a track first"));
      fillSelect(carSelect, [], t("Pick a track first"));
      firstLoad = false;
      await runSearch();   // shows "pick a track" instead of the loading notice
      return;
    }
    if (venue.layouts.length === 0) {
      // A known track nobody has driven yet — still selectable, with every class.
      hintBox.appendChild(el("div", { class: "notice" }, t("No laps recorded at {0} yet — be the first!", [venue.venue])));
      try {
        fillClassOptions(await api.catalogClassOptions());
      } catch {
        fillSelect(classSelect, [], t("Couldn't load classes"));
      }
      fillSelect(carSelect, [], t("No cars yet"));
      firstLoad = false;
      await runSearch();
      return;
    }
    if (venue.layouts.length > 1) {
      layoutSelect.innerHTML = "";
      const busiest = [...venue.layouts].sort((a, b) => b.lap_count - a.lap_count)[0];
      // V1.0.4: layouts with laps first, the ones nobody has driven yet in their own group at the end
      appendGrouped(layoutSelect, [...venue.layouts].sort((a, b) => b.lap_count - a.lap_count), (l) => l.lap_count > 0,
        (l) => el("option", { value: l.track_name }, `${layoutOptionLabel(l, venue.layouts)} · ${lapsLabel(l.lap_count)}`));
      layoutSelect.value = busiest.track_name; // the most-driven variant first
      if (firstLoad && wanted.track && venue.layouts.some((l) => l.track_name === wanted.track)) layoutSelect.value = wanted.track;
      layoutField.style.display = "";
    }
    currentTrack = venue.layouts.length > 1 ? layoutSelect.value : venue.layouts[0].track_name;
    await onTrackResolved();
  }

  async function onTrackResolved() {
    try {
      const [classOptions, cars] = await Promise.all([api.catalogClassOptions(currentTrack), api.catalogCars(currentTrack)]);
      fillClassOptions(classOptions);
      fillSelect(carSelect, cars, t("No cars at this track yet"));
      if (cars.length) carSelect.value = firstLoad && wanted.car && cars.includes(wanted.car) ? wanted.car : cars[0];
      if (firstLoad && wanted.car && cars.includes(wanted.car)) setMode("car");
    } catch (err) {
      fillSelect(classSelect, [], t("Couldn't load classes"));
      fillSelect(carSelect, [], t("Couldn't load cars"));
    }
    firstLoad = false;
    await runSearch();
  }

  let searchTimer = null;
  trackSearch.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => loadVenues(trackSearch.value.trim()), 250);
  });
  venueSelect.addEventListener("change", onVenueChange);
  layoutSelect.addEventListener("change", async () => {
    currentTrack = layoutSelect.value;
    await onTrackResolved();
  });
  periodSelect.addEventListener("change", () => { days = Number(periodSelect.value) || 0; runSearch(); });
  teamSelect.addEventListener("change", () => { teamId = Number(teamSelect.value) || null; runSearch(); });
  classSelect.addEventListener("change", () => runSearch());
  carSelect.addEventListener("change", () => runSearch());

  function setMode(next) {
    mode = next;
    classField.style.display = mode === "class" ? "" : "none";
    carField.style.display = mode === "car" ? "" : "none";
    modeToggle.querySelector("#modeClassBtn").classList.toggle("active", mode === "class");
    modeToggle.querySelector("#modeCarBtn").classList.toggle("active", mode === "car");
  }
  setMode("class");

  modeToggle.querySelector("#modeClassBtn").addEventListener("click", () => { setMode("class"); runSearch(); });
  modeToggle.querySelector("#modeCarBtn").addEventListener("click", () => { setMode("car"); runSearch(); });

  async function runSearch() {
    const track = currentTrack;
    const key = mode === "class" ? classSelect.value : carSelect.value;
    if (!track || !key) {
      resultsBox.innerHTML = "";
      resultsBox.appendChild(
        el("div", { class: "empty-state" }, mode === "class" ? t("Pick a track and class (or an exact car) to see the standings.") : t("Pick both a track and a car to search."))
      );
      return;
    }
    const seq = ++searchSeq;
    resultsBox.setAttribute("aria-busy", "true");
    // Say that the table is loading (before, the "pick a track" text stayed until it came,
    // which looked as if the choice had not worked); a table already shown stays until the new one
    if (!resultsBox.querySelector("table")) showLoading();
    try {
      const entries = mode === "class"
        ? await api.classLeaderboard(track, key, 20, filters())
        : await api.carLeaderboard(track, key, 20, filters());
      if (seq !== searchSeq) return;   // a newer choice is already loading
      resultsBox.innerHTML = "";
      const boardLink = link.leaderboard(track, key, { days: days || undefined, team: teamId || undefined });
      resultsBox.appendChild(el("div", { class: "board-head" }, [
        el("h2", { class: "board-title" }, [`${boardTrackLabel()} · `, mode === "class" ? classDot(key) : key]),
        copyLinkButton(() => boardLink),
      ]));
      if (mode === "class") {
        const slot = el("div");
        resultsBox.appendChild(slot);
        showReference(slot, track, key);
      }
      resultsBox.appendChild(renderTable(entries, { filtered: Boolean(days || teamId), showCar: mode === "class" }));
      updateFilterSummary();
      // Keep the choice in the address (a link opens this table); no re-render
      // The readable address of this table (a link opens the same table)
      setAddress(boardLink, resultsBox);
      setTitle(`${boardTrackLabel()} · ${key}`, resultsBox);
    } catch (err) {
      if (seq !== searchSeq) return;
      resultsBox.innerHTML = "";
      resultsBox.appendChild(loadError(err, runSearch));
    } finally {
      if (seq === searchSeq) resultsBox.removeAttribute("aria-busy");
    }
  }
  let searchSeq = 0;

  // "Monza · Hypercar · last 7 days": what the (maybe closed) filter box has chosen
  function updateFilterSummary() {
    const parts = [];
    if (currentTrack) parts.push(boardTrackLabel());
    const key = mode === "class" ? classSelect.value : carSelect.value;
    if (key) parts.push(key);
    if (days) parts.push(days === 7 ? t("Last 7 days") : t("Last 30 days"));
    if (teamId && teamSelect.selectedOptions[0]) parts.push(teamSelect.selectedOptions[0].textContent);
    filterSummary.textContent = parts.join(" · ");
  }

  // the venue's readable name, with the layout as an addition where the venue has several ("Silverstone · WEC")
  function boardTrackLabel() {
    const venue = venues.find((v) => v.venue === venueSelect.value);
    if (!venue) return currentTrack;
    const layout = venue.layouts.find((l) => l.track_name === currentTrack);
    return trackDisplay(venue.venue, layout && layout.layout, venue.layouts.length);
  }

  function showLoading() {
    resultsBox.innerHTML = "";
    resultsBox.appendChild(el("div", { class: "empty-state empty-state--loading" }, t("Loading standings…")));
  }

  // A loading notice from the start (the busiest track is chosen by itself, see loadVenues)
  showLoading();

  const teamsReady = loadMyTeams();
  if (wanted.team) await teamsReady;   // a team link: the first table already needs it
  await loadVenues("");
}

const SECTORS = [0, 1, 2];

// V1.1: the reference hotlap of the class and, behind it, the signed-in driver's own best in percent of it. Their
// best of all time, not the row of a filtered table; without a reference the slot stays empty.
export async function showReference(slot, track, carClass) {
  const refs = await loadReferences(track);
  const ref = refs && refs.byClass[carClass];
  if (!ref) return;
  const driven = !ref.calculated && ref.hotlap > 0;
  const line = el("p", { class: "ref-line" }, driven
    ? [`${t("Reference (Hotlap/Q)")}: `, el("span", { class: "lap-time" }, referenceTime(ref.hotlap)), ` · ${patchText(ref)}`]
    : `${t("Calculated only, no driven hotlap")} · ${patchText(ref)}`);
  slot.appendChild(el("div", { class: "ref-block" }, [line, sourceNote(refs.source, [ref])]));
  if (!driven || !store.isSignedIn()) return;
  try {
    const answer = await api.circuitCards([track]);
    const own = answer.tracks?.[track]?.my_class_bests?.[carClass];
    const percent = own ? hotlapPercent(own.lap_time, ref) : null;
    if (percent !== null) line.appendChild(el("span", { class: "ref-own" }, ` · ${t("Your best {0} = {1}", [formatLapTime(own.lap_time), percentText(percent)])}`));
  } catch {
    // the reference stays without the own figure
  }
}

// V1.0.6 WP-4: only the classes / choices somebody has driven
// V1.0.9: "?class=LMP2" of an old link is "LMP2 ELMS" today
function currentClassName(name) {
  return name && name.toUpperCase() === "LMP2" ? "LMP2 ELMS" : name;
}

export const withLaps = (options) => (Array.isArray(options) ? options : []).filter((o) => o && o.lap_count > 0);

// a phone-sized screen (the filter box starts closed there); jsdom / old browsers without matchMedia: wide
export function isNarrowScreen() {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(max-width: 700px)").matches;
}

// V1.0.6 WP-4: the car of a ranked lap: the model, the livery of that lap small below it. null without a model
// (an older server / a lap with no model): then nothing is shown rather than a guess.
export function carCell(entry, { inline = false } = {}) {
  const model = entry.car_model || entry.car_name;
  if (!model) return null;
  const livery = entry.car_name && entry.car_name !== model ? entry.car_name : null;
  return el(inline ? "div" : "td", { class: inline ? "lb-car lb-car--inline" : "lb-car" }, [
    el("div", { class: "lb-car__model" }, model),
    livery ? el("div", { class: "lb-car__livery subtitle" }, livery) : null,
    // V1.2.1.1: small, without a column of its own; nothing where it is not known (laps of clients before 1.1)
    entry.game_version != null ? el("div", { class: "lb-car__version subtitle" }, t("LMU version {0}", [entry.game_version])) : null,
  ]);
}

// V1.0.5 WP-E: the fastest time of each sector among the rows (null / 0 = not timed: never a best)
export function bestSectorValues(entries) {
  return SECTORS.map((i) => {
    const values = entries.map((e) => (e.sector_times || [])[i]).filter((v) => Number.isFinite(v) && v > 0);
    return values.length ? Math.min(...values) : null;
  });
}

// "30.123 · 29.100 · —": each sector in its own span, the table's fastest one marked (.sector--best)
export function sectorCell(entry, bests) {
  const spans = [];
  SECTORS.forEach((i) => {
    const value = (entry.sector_times || [])[i];
    const timed = Number.isFinite(value) && value > 0;
    if (i) spans.push(" · ");
    const best = timed && bests[i] !== null && value === bests[i];
    spans.push(el("span", { class: best ? "sector--best" : "", title: best ? t("Fastest sector {0} in this table", [i + 1]) : null }, timed ? value.toFixed(3) : "—"));
  });
  return el("td", { class: "sector-cells" }, spans);
}

// the theoretical best lap: only where the server sent one (all three sectors timed); marked as such
export function theoreticalCell(entry) {
  if (!Number.isFinite(entry.theoretical_best)) return el("td", { class: "lap-theory" }, "—");
  const gain = entry.lap_time - entry.theoretical_best;
  const title = t("Theoretical best: the sum of this driver's three fastest sectors ({0}). {1} s faster than the best lap.", [
    (entry.best_sectors || []).map((v) => (Number.isFinite(v) ? v.toFixed(3) : "—")).join(" · "), gain.toFixed(3)]);
  return el("td", { class: "lap-theory", title }, formatLapTime(entry.theoretical_best));
}

export function renderTable(entries, { filtered = false, showCar = false } = {}) {
  if (!entries.length) {
    return el("div", { class: "empty-state" }, filtered ? t("No valid laps for this filter.") : t("No valid laps recorded here yet."));
  }

  const leader = entries[0].lap_time;
  const bests = bestSectorValues(entries);
  const rows = entries.map((entry, i) => {
    const pos = i + 1;
    return el("tr", {}, [
      el("td", { class: "lb-pos" }, el("span", { class: `pos-badge ${pos === 1 ? "p1" : ""}` }, String(pos))),
      // the car sits in its own column on a wide screen, below the name on a phone (css hides the other)
      el("td", { class: "lb-driver" }, [el("a", { href: link.driver(entry.driver_id, entry.driver_name) }, entry.driver_name), showCar ? carCell(entry, { inline: true }) : null]),
      showCar ? (carCell(entry) || el("td", { class: "lb-car" }, "—")) : null,
      el("td", { class: "lb-time" }, el("span", { class: "lap-time" }, formatLapTime(entry.lap_time))),
      // The gap to P1, and the sectors in seconds (not "0:29.425")
      el("td", { class: "lap-gap" }, pos === 1 ? "—" : `+${(entry.lap_time - leader).toFixed(3)}`),
      sectorCell(entry, bests),
      theoreticalCell(entry),
      el(
        "td",
        { class: "lb-status" },
        el("span", { class: `tag ${entry.is_valid ? "tag--valid" : "tag--invalid"}` }, entry.is_valid ? t("valid") : t("invalid"))
      ),
      el("td", { class: "col-date" }, formatDate(entry.driven_at || entry.uploaded_at)),
      // Open this exact lap in the analysis as Lap 1, then "Runde vergleichen" picks what to compare it with.
      el("td", { class: "lb-open" }, entry.lap_id != null ? el("a", { href: link.analysis({ a: entry.lap_id }) }, t("Analyse")) : ""),
    ]);
  });

  const heads = ["#", t("Driver"), ...(showCar ? [t("Car")] : []), t("Lap"), t("Gap"), t("Sectors"), t("Theoretical best"), t("Status"), t("Set"), t("Analysis")];
  const table = el("table", { class: "timing-table timing-table--cards" }, [
    el("thead", {}, el("tr", {}, heads.map((h) => el("th", { class: h === t("Car") ? "lb-car" : "" }, h)))),
    el("tbody", {}, rows),
  ]);

  return table;
}
