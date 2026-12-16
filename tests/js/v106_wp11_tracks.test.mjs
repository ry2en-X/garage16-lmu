// V1.0.6 WP-11: short track names as the fallback of trackLabel, the session type reads "Qualifying"
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
const { shortTrackName, trackLabel } = await import("../../web/js/core/tracks.js");

const cases = {
  "Daytona International Speedway Road Course": "Daytona", "Bahrain International Circuit": "Bahrain",
  "Circuit Paul Ricard": "Paul Ricard", "Circuit de Barcelona-Catalunya": "Barcelona", "Autodromo Nazionale Monza": "Monza",
  "Autódromo José Carlos Pace": "Interlagos", "Circuit de la Sarthe": "Le Mans", "Circuit of the Americas": "COTA",
  "Circuito Espanya": "Circuito Espanya", "My Mod Track": "My Mod Track", "": "",
};
for (const [raw, short] of Object.entries(cases)) {
  assert.equal(shortTrackName(raw), short, raw);
  assert.equal(trackLabel(raw), short, raw);
}
assert.equal(trackLabel("Bahrain International Circuit", "Bahrain · Paddock"), "Bahrain · Paddock");
const { sessionTypeLabel } = await import("../../web/js/pages/training.js");
assert.equal(sessionTypeLabel(5), "Qualifying");
console.log("V106_WP11_TRACKS-OK");
