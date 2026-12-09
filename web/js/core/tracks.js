// tracks.js — one name per track on every page.
//
// LMU reports its own track strings ("Algarve International Circuit", "Autodromo Nazionale Monza");
// the leaderboard groups them into venues with readable names ("Portimão (Algarve)", "Monza" —
// server/catalog/catalog.py). Before V1.0.1 the dashboard, the driver profile, the activity feeds and the
// analysis showed the raw LMU string while the leaderboard showed the venue name, so the same track
// had two names. Now every page shows the venue name. V1.0.5 WP-E: a venue with several driven layouts
// (Silverstone WEC / ELMS / National, Le Mans / Mulsanne) shows the layout as an addition,
// "Silverstone · WEC" — not the raw LMU string any more ("Silverstone Grand Prix Circuit - WEC/ELMS").
//
// The mapping comes from GET /leaderboard/catalog/venues, loaded once per page load. trackLabel()
// never waits and never fails: before the list has arrived (or if it can't be loaded) it returns
// the LMU string unchanged, so a page is never blocked or broken by it.

import { api } from "./api.js";

let labels = new Map();
let pending = null;

export function loadTrackNames() {
  if (!pending) {
    pending = Promise.resolve()
      .then(() => api.catalogVenues())
      .then((venues) => {
        const next = new Map();
        for (const venue of Array.isArray(venues) ? venues : []) {
          const layouts = Array.isArray(venue.layouts) ? venue.layouts : [];
          for (const layout of layouts) {
            if (layout.track_name) next.set(layout.track_name, trackDisplay(venue.venue, layout.layout, layouts.length, layout.track_name));
          }
        }
        labels = next;
      })
      .catch(() => {
        pending = null; // try again on the next page
      });
  }
  return pending;
}

// V1.0.5 WP-E: "Silverstone · WEC" — the venue, plus the layout where the venue has several (and the layout has a name)
// `layout` undefined = the server sent no layout names (an older one): the raw string stays where it tells layouts apart
export function trackDisplay(venue, layout, layoutCount, raw) {
  if (layoutCount > 1 && layout === undefined && raw) return raw;
  return layout && layoutCount > 1 ? `${venue} · ${layout}` : venue;
}

// The name to show for a raw LMU track string. `serverDisplay` is the readable name the server sent
// next to it (track_display) — preferred, as it needs no catalog request.
export function trackLabel(raw, serverDisplay) {
  if (!raw) return serverDisplay || "";
  return serverDisplay || labels.get(raw) || raw;
}

// V1.0.5 WP-E: the entry of a layout dropdown inside one venue: its short name ("WEC"), the raw string
// where the layout has no name of its own or two layouts of the venue would read the same
export function layoutOptionLabel(layout, siblings) {
  const name = layout.layout || "";
  const same = (siblings || []).filter((l) => (l.layout || "") === name).length;
  return name && same === 1 ? name : layout.track_name;
}

// for tests
export function _resetTrackNames() {
  labels = new Map();
  pending = null;
}
