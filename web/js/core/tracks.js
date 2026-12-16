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
  return serverDisplay || labels.get(raw) || shortTrackName(raw);
}

// V1.0.6 WP-11: the fallback while the venue list has not arrived: the same short names as the server
// (server/catalog/catalog.py VENUES) and the client (client/tracks.py); tests/web/test_v106_track_names.py compares them.
export const SHORT_VENUES = [
  ["Bahrain", ["bahrain", "sakhir"]], ["Barcelona", ["barcelona", "catalunya"]], ["Le Mans", ["sarthe", "lemans"]],
  ["COTA", ["cota", "americas"]], ["Paul Ricard", ["paulricard", "ricard"]], ["Daytona", ["daytona"]], ["Fuji", ["fuji"]],
  ["Long Beach", ["longbeach"]], ["Imola", ["imola", "enzoedino", "enzo"]], ["Indianapolis", ["indianapolis"]],
  ["Interlagos", ["interlagos", "carlospace"]], ["Lusail", ["lusail", "qatar"]], ["Road Atlanta", ["roadatlanta", "michelin"]],
  ["Monza", ["monza"]], ["Portimão", ["portimao", "algarve"]], ["Sebring", ["sebring"]], ["Silverstone", ["silverstone"]],
  ["Spa", ["spa", "francorchamps"]], ["Watkins Glen", ["watkinsglen", "watkins"]], ["Laguna Seca", ["lagunaseca", "weathertech"]],
];

const fold = (text) => String(text || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

// the short venue name of a raw LMU string ("Daytona International Speedway Road Course" -> "Daytona"); a track
// that is not listed stays exactly as LMU sent it. The layout is left out (the server's list adds it).
export function shortTrackName(raw) {
  const cleaned = String(raw || "").trim();
  const words = fold(cleaned).split(/[^a-z0-9]+/).filter(Boolean);
  const compact = words.join("");
  for (const [name, keywords] of SHORT_VENUES) {
    if (keywords.some((k) => (k.length >= 5 ? compact.includes(k) : words.includes(k)))) return name;
  }
  return cleaned;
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
