// pages/circuits.js — circuit library: every track as a card, built entirely
// from uploads (plus the seeded venue list, see server/catalog/catalog.py) — nobody enters a
// track by hand. A card shows the layouts LMU has sent, lap/driver counts and the
// record of every class driven there (V1.0.7); the outline is drawn from that
// fastest lap's own position data, so a new track gets a map by itself.
//
// Outlines need a signed-in driver (they read a telemetry file); without one the
// cards still show everything else.

import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { el, formatLapTime } from "../core/format.js";
import { loadError } from "../core/load_error.js";
import { cssVar, fitCanvas } from "../analysis/charts.js";
import { fitView, formatMetres } from "../analysis/model.js";

import { t, tp } from "../core/i18n.js";
import { link, slugify } from "../core/link.js";
import { classDot, currentClassSlug } from "../core/class_mark.js";
import { formatGap } from "../core/goal.js";
import { routeQuery, setAddress } from "../core/router.js";
import { hotlapPercent, loadReferences, patchText, percentText, referenceTime, sourceNote } from "../core/references.js";
const OUTLINE_HEIGHT = 170;


export function drawOutline(canvas, outline) {
  const fit = fitCanvas(canvas, OUTLINE_HEIGHT);
  if (!fit) return false;
  const { ctx, w, h } = fit;
  const view = fitView(outline.x, outline.y, w, h, 14);
  if (!view) return false;
  ctx.clearRect(0, 0, w, h);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const path = () => {
    ctx.beginPath();
    let pen = false;
    for (let i = 0; i < outline.x.length; i++) {
      if (outline.x[i] === null || outline.y[i] === null) {
        pen = false;
        continue;
      }
      const x = view.toX(outline.x[i]);
      const y = view.toY(outline.y[i]);
      if (!pen) {
        ctx.moveTo(x, y);
        pen = true;
      } else {
        ctx.lineTo(x, y);
      }
    }
    ctx.stroke();
  };
  ctx.strokeStyle = cssVar("--hairline", "#2C3136");
  ctx.lineWidth = 7;
  path();
  ctx.strokeStyle = cssVar("--text", "#ECEDEE");
  ctx.lineWidth = 2.2;
  path();
  const mark = (index, color, radius) => {
    if (outline.x[index] === null || outline.x[index] === undefined) return;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(view.toX(outline.x[index]), view.toY(outline.y[index]), radius, 0, Math.PI * 2);
    ctx.fill();
  };
  // The line itself has no colour: on this page colours mean car classes (and gold "your record")
  const { start, step } = outline.grid;
  for (const distance of outline.sectors || []) {
    mark(Math.min(Math.max(Math.round((distance - start) / step), 0), outline.x.length - 1), cssVar("--text-muted", "#8B9199"), 4);
  }
  mark(0, cssVar("--signal", "#E0472B"), 5);      // start and finish
  return true;
}

// V1.0.5: the cards of a page ask for their outline and "my best" TOGETHER — layouts that want theirs
// in the same moment (the first screenful, or all at once without IntersectionObserver) become one
// request to /circuits/cards instead of two requests per layout.
const CARD_BATCH = 24;

export function createCardLoader(delayMs = 30) {
  let queue = new Map();   // track name -> [{ resolve, reject }]
  let timer = null;
  async function flush() {
    timer = null;
    const waiting = queue;
    queue = new Map();
    const names = [...waiting.keys()];
    for (let i = 0; i < names.length; i += CARD_BATCH) {
      const chunk = names.slice(i, i + CARD_BATCH);
      try {
        const answer = await api.circuitCards(chunk);
        for (const name of chunk) {
          const entry = (answer.tracks || {})[name] || { outline: null, error: t("No outline yet."), status: 404, my_best: null };
          waiting.get(name).forEach((w) => w.resolve(entry));
        }
      } catch (err) {
        for (const name of chunk) waiting.get(name).forEach((w) => w.reject(err));
      }
    }
  }
  return {
    load(trackName) {
      return new Promise((resolve, reject) => {
        if (!queue.has(trackName)) queue.set(trackName, []);
        queue.get(trackName).push({ resolve, reject });
        if (!timer) timer = setTimeout(flush, delayMs);
      });
    },
  };
}

// V1.0.7: the record of every class on a layout. An older server only sends the fastest lap of all.
export function layoutRecords(layout) {
  if (Array.isArray(layout.records)) return layout.records;
  return layout.fastest && layout.fastest.car_class ? [layout.fastest] : [];
}

// One row per class: class (-> its leaderboard), time (-> the lap), driver and car; showMine() adds the signed-in
// driver's own best of that class with the gap and the comparison.
function recordTable(layout, records, signedIn) {
  const slots = new Map();
  const rows = records.map((r) => {
    const mine = el("div", { class: "circuit__mine" });
    slots.set(r.car_class, mine);
    const time = formatLapTime(r.lap_time);
    return el("tr", { "data-class": r.car_class, "data-color": slugify(r.car_class) }, [
      el("th", { scope: "row" }, el("a", { class: "class-badge", href: link.leaderboard(layout.track_name, r.car_class), title: t("Leaderboard") }, r.car_class)),
      el("td", { class: "circuit__time" }, [
        signedIn ? el("a", { class: "lap-time", href: link.analysis({ a: r.lap_id }), title: t("Open this lap") }, time) : el("span", { class: "lap-time" }, time),
        mine,
      ]),
      el("td", { class: "circuit__holder" }, [
        el("a", { href: link.driver(r.driver_id, r.driver_name) }, r.driver_name),
        el("div", { class: "circuit__car" }, r.car_model || ""),
      ]),
    ]);
  });
  const table = el("table", { class: "circuit__records" }, [
    el("thead", {}, el("tr", {}, [el("th", { scope: "col" }, t("Class")), el("th", { scope: "col" }, t("Record")), el("th", { scope: "col" }, t("Driver"))])),
    el("tbody", {}, rows),
  ]);
  function showMine(bests) {
    for (const r of records) {
      const slot = slots.get(r.car_class);
      const own = (bests || {})[r.car_class];
      slot.textContent = "";
      if (!own) continue;
      if (own.id === r.lap_id) {
        slot.appendChild(el("span", { class: "circuit__own-record" }, t("Your record")));
        continue;
      }
      slot.appendChild(el("span", {}, `${t("You")} ${formatLapTime(own.lap_time)}`));
      slot.appendChild(document.createTextNode(" "));
      slot.appendChild(el("span", { class: "circuit__gap" }, formatGap(own.lap_time - r.lap_time)));
      slot.appendChild(document.createTextNode(" "));
      slot.appendChild(el("a", { class: "circuit__compare", href: link.analysis({ a: own.id, b: r.lap_id }),
        "aria-label": t("Compare my lap with the {0} record", [r.car_class]) }, t("Compare")));
    }
  }
  return { table, showMine };
}

// V1.1: the reference times of Ohne Speed for the classes shown, in their own table (a reference is not a record);
// behind each the signed-in driver's own best in percent of the hotlap. null when none of the classes has one.
export function referenceBlock(refs, classes, bests = {}) {
  const shown = refs ? classes.map((c) => refs.byClass[c]).filter(Boolean) : [];
  if (!shown.length) return null;
  const rows = shown.map((ref) => {
    const own = (bests || {})[ref.car_class];
    const percent = own ? hotlapPercent(own.lap_time, ref) : null;
    const driven = !ref.calculated && ref.hotlap > 0;
    return el("tr", { "data-class": ref.car_class }, [
      el("th", { scope: "row" }, classDot(ref.car_class)),
      el("td", {}, driven
        ? [el("span", { class: "lap-time" }, referenceTime(ref.hotlap)), el("div", { class: "ref-patch" }, patchText(ref))]
        : [el("span", { class: "ref-patch" }, t("Calculated only, no driven hotlap")), el("div", { class: "ref-patch" }, patchText(ref))]),
      el("td", { class: "ref-own" }, percent === null ? "" : percentText(percent)),
    ]);
  });
  const anyOwn = shown.some((ref) => bests?.[ref.car_class] && hotlapPercent(bests[ref.car_class].lap_time, ref) !== null);
  return el("div", { class: "circuit__reference" }, [
    el("table", { class: "circuit__records ref-table" }, [
      el("thead", {}, el("tr", {}, [el("th", { scope: "col" }, t("Class")), el("th", { scope: "col" }, t("Reference (Hotlap/Q)")),
        el("th", { scope: "col", class: "ref-own" }, anyOwn ? t("Your best") : "")])),
      el("tbody", {}, rows),
    ]),
    sourceNote(refs.source, shown),
  ]);
}

// `only`: a class name (the filter above the cards) or "". `known`: the classes LMU has, for "no record yet".
function layoutBlock(layout, observer, cards = createCardLoader(), only = "", known = []) {
  const signedIn = store.isSignedIn();
  const canvas = el("canvas", { class: "circuit__canvas", "aria-label": t("Outline of {0}", [layout.track_name]) });
  const outlineBox = el("div", { class: "circuit__outline" }, canvas);
  const meta = el("div", { class: "circuit__meta" });
  const hasLaps = layout.lap_count > 0;
  const all = layoutRecords(layout);
  const records = only ? all.filter((r) => r.car_class === only) : all;
  const board = records.length ? recordTable(layout, records, signedIn) : null;

  // The training history of my fastest lap's car here (V1.0.5 WP-G)
  const mine = el("div", { class: "circuit__history-line subtitle", style: "margin:8px 0 0;" });
  function showMine(card) {
    if (board) board.showMine(card.my_class_bests);
    mine.textContent = "";
    const best = card.my_best;
    if (!best) mine.textContent = t("You have no analysable lap on this layout yet.");
    else if (best.car_model) mine.appendChild(el("a", { class: "circuit__history", href: link.training({ track: layout.track_name, car: best.car_model }) }, t("My history with the {0}", [best.car_model])));
  }

  // V1.1: references are public, so they come for everybody when the card scrolls into view
  const referenceHost = el("div");
  let refs = null;
  let bests = {};
  let referencesAsked = false;
  const drawReference = () => {
    referenceHost.innerHTML = "";
    const classes = records.map((r) => r.car_class);
    if (only && !classes.includes(only)) classes.push(only);
    const node = referenceBlock(refs, classes, bests);
    if (node) referenceHost.appendChild(node);
  };
  async function showReferences() {
    if (referencesAsked || !hasLaps) return;
    referencesAsked = true;
    refs = await loadReferences(layout.track_name);
    drawReference();
  }

  let loaded = false;
  async function loadOutline() {
    if (loaded || !hasLaps || !signedIn) return;
    loaded = true;
    const session = store.getSession();
    try {
      const card = await cards.load(layout.track_name);
      if (session && session.driverId != null) {
        showMine(card);
        bests = card.my_class_bests || {};
        drawReference();
      }
      if (!card.outline) throw Object.assign(new Error(card.error || t("No outline yet.")), { status: card.status });
      if (!drawOutline(canvas, card.outline)) throw new Error(t("Cannot draw here."));
      if (!meta.querySelector("[data-length]")) meta.prepend(el("span", { class: "tag", "data-length": "1" }, formatMetres(card.outline.length_m)));
    } catch (err) {
      loaded = false; // allow a retry when it scrolls into view again
      outlineBox.innerHTML = "";
      outlineBox.appendChild(el("div", { class: "subtitle", style: "margin:0;" }, err.status === 404 ? t("No outline yet.") : err.message));
    }
  }

  const children = [el("div", { class: "circuit__name" }, layout.track_name)];
  if (!hasLaps) {
    children.push(el("div", { class: "subtitle", style: "margin:0;" }, t("No laps yet — be the first!")));
  } else {
    if (signedIn) children.push(outlineBox);
    meta.appendChild(el("span", { class: "tag" }, tp("{0} lap", "{0} laps", layout.lap_count)));
    meta.appendChild(el("span", { class: "tag" }, tp("{0} driver", "{0} drivers", layout.driver_count)));
    children.push(meta);
    if (board) children.push(board.table);
    children.push(referenceHost);
    if (only) {
      if (!board) children.push(el("div", { class: "circuit__open" }, t("No {0} record here yet.", [only])));
    } else {
      const open = known.filter((c) => !all.some((r) => r.car_class === c));
      if (open.length) children.push(el("div", { class: "circuit__open" }, [el("span", {}, t("No record yet:")), ...open.map(classDot)]));
    }
    children.push(signedIn ? mine : el("div", { class: "subtitle", style: "margin:8px 0 0;" }, t("Sign in to see the outline and compare laps.")));
  }
  const block = el("div", { class: "circuit__layout" }, children);
  if (hasLaps) {
    const load = () => { showReferences(); loadOutline(); };
    if (observer) observer.observe(block, load);
    else load();
  }
  return block;
}

// the classes to choose from: LMU's own, and whatever else has a record (a new class), in the order the server uses
export function classChoices(known, venues) {
  const driven = new Set(venues.flatMap((v) => v.layouts.flatMap((l) => layoutRecords(l).map((r) => r.car_class))));
  const out = [...known];
  for (const name of driven) {
    if (out.includes(name)) continue;
    const near = out.map((c) => c.startsWith(`${name} `)).lastIndexOf(true);   // an older server's bare name next to its variants
    if (near >= 0) out.splice(near + 1, 0, name);
    else out.push(name);
  }
  return out;
}

export async function renderCircuits(container) {
  container.classList.add("panel--wide");
  container.appendChild(el("h1", {}, t("Circuits")));
  container.appendChild(el("p", { class: "subtitle" }, t("Every track with the record of each class. Everything here is built from the laps drivers upload.")));

  const search = el("input", { id: "circuitSearch", type: "search", placeholder: t("Search a track, e.g. Fuji, Le Mans, Spa…"), autocomplete: "off" });
  const classFilter = el("div", { class: "class-filter", role: "group", "aria-labelledby": "circuitClassLabel" });
  container.appendChild(el("div", { class: "inline-form section" }, [
    el("div", { class: "field" }, [el("label", { for: "circuitSearch" }, t("Find a track")), search]),
    el("div", { class: "field class-field" }, [el("span", { id: "circuitClassLabel", class: "field__label" }, t("Class")), classFilter]),
  ]));
  const list = el("div", { class: "circuits" });
  container.appendChild(list);

  // Outlines load when their card scrolls into view (a long list is not 40 requests at once).
  const callbacks = new WeakMap();
  const io = typeof IntersectionObserver === "function"
    ? new IntersectionObserver((entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const cb = callbacks.get(entry.target);
          if (cb) cb();
          io.unobserve(entry.target);
        }
      }, { rootMargin: "200px" })
    : null;
  const observer = io ? { observe: (node, cb) => { callbacks.set(node, cb); io.observe(node); } } : null;

  const cards = createCardLoader();

  let answer = null;                              // the last answer of the server: the class filter needs no new one
  const askedClass = routeQuery().get("class") || "";   // /circuits?class=gt3
  let wanted = currentClassSlug(askedClass);
  if (wanted !== askedClass) setAddress(link.page("circuits", { class: wanted }));   // V1.0.9: an old "lmp2" link

  // One button per class in its colour; a click on the chosen one goes back to all classes.
  function showChoices(choices, only) {
    const focused = classFilter.contains(document.activeElement) ? document.activeElement.value : null;
    classFilter.innerHTML = "";
    for (const name of ["", ...choices]) {
      const button = el("button", { type: "button", value: name ? slugify(name) : "", "aria-pressed": name === only ? "true" : "false" }, name || t("All classes"));
      if (name) button.setAttribute("data-color", slugify(name));
      button.addEventListener("click", () => {
        wanted = name === only ? "" : button.value;
        setAddress(link.page("circuits", { class: wanted }));
        if (answer) draw(search.value.trim());
      });
      classFilter.appendChild(button);
      if (focused === button.value) button.focus();
    }
  }

  function draw(q) {
    const venues = answer.venues;
    const known = Array.isArray(answer.classes) ? answer.classes : [];
    const choices = classChoices(known, venues);
    const only = choices.find((c) => slugify(c) === wanted) || "";
    showChoices(choices, only);
    list.innerHTML = "";
    if (!venues.length) {
      list.appendChild(el("div", { class: "empty-state" }, q ? t("No track matches \"{0}\".", [q]) : t("No tracks yet.")));
      return;
    }
    // Tracks with laps as cards (busiest first; with a class chosen: those with a record of it first); the
    // not-yet-driven ones as one compact list underneath instead of a dozen empty cards.
    const has = (v) => (only && v.layouts.some((l) => layoutRecords(l).some((r) => r.car_class === only)) ? 1 : 0);
    const driven = venues.filter((v) => v.layouts.length).sort((x, y) => has(y) - has(x) || y.lap_count - x.lap_count || x.venue.localeCompare(y.venue));
    const empty = venues.filter((v) => !v.layouts.length).sort((x, y) => x.venue.localeCompare(y.venue));
    for (const venue of driven) {
      const here = new Set(venue.layouts.flatMap((l) => layoutRecords(l).map((x) => x.car_class)));
      const stripe = choices.filter((c) => here.has(c) && (!only || c === only));
      list.appendChild(el("div", { class: "card circuit" }, [
        el("h2", {}, [venue.venue, venue.venue_full && venue.venue_full !== venue.venue ? el("small", { class: "circuit__full" }, ` ${venue.venue_full}`) : null]),
        el("div", { class: "circuit__layouts" }, venue.layouts.map((layout) => layoutBlock(layout, observer, cards, only, known))),
        el("div", { class: "circuit__stripe", "aria-hidden": "true" }, stripe.map((c) => el("span", { "data-color": slugify(c) }))),
      ]));
    }
    if (empty.length) {
      list.appendChild(el("div", { class: "card circuit circuit--undriven" }, [
        el("h2", {}, t("Not driven yet")),
        el("p", { class: "subtitle", style: "margin:0 0 8px;" }, t("No laps yet — be the first!")),
        el("div", { class: "circuit__names" }, empty.map((v) => el("span", { class: "tag" }, v.venue))),
      ]));
    }
  }

  let asked = 0;
  async function load(q) {
    const seq = ++asked;
    list.innerHTML = "";
    list.appendChild(el("div", { class: "notice" }, t("Loading…")));
    try {
      const body = await api.analysisCircuits(q || undefined);
      if (seq !== asked) return;                  // a newer search is on its way
      answer = body;
    } catch (err) {
      if (seq !== asked) return;
      answer = null;
      list.innerHTML = "";
      list.appendChild(loadError(err, () => load(q)));
      return;
    }
    draw(q);
  }

  let timer = null;
  search.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => load(search.value.trim()), 250);
  });
  await load("");
}
