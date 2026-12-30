// V1.0.5 WP-H — the circuit page's card loader: layouts wanting their outline in the same moment
// become ONE request to /circuits/cards (before: two per layout); big lists are split into chunks.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/circuits", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");
dom.window.localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true }));

const calls = [];
globalThis.fetch = async (url) => {
  calls.push(String(url));
  const u = new URL(url, "http://x");
  const tracks = {};
  for (const name of u.searchParams.getAll("track_name")) {
    tracks[name] = name === "Nowhere" ? { outline: null, error: "No valid lap on this track yet.", status: 404, my_best: null }
      : { outline: { length_m: 1000 }, error: null, status: null, my_best: { lap_time: 90 } };
  }
  return { ok: true, status: 200, json: async () => ({ tracks }) };
};

const { createCardLoader } = await import("../../web/js/pages/circuits.js");
const loader = createCardLoader(5);
const names = Array.from({ length: 30 }, (_, i) => `Track ${i}`);
names.push("Nowhere", "Track 3");   // a layout twice (e.g. in two venues) is asked once
const results = await Promise.all(names.map((n) => loader.load(n)));
assert.equal(calls.length, 2, "32 layouts -> 31 names -> two chunks of at most 24, not 64 requests");
const asked = calls.flatMap((c) => new URL(c, "http://x").searchParams.getAll("track_name"));
assert.equal(new Set(asked).size, 31);
assert.equal(results[0].outline.length_m, 1000);
assert.equal(results[30].status, 404);
assert.equal(results[31].outline.length_m, 1000, "duplicate asks are answered too");
assert.ok(calls.every((c) => c.includes("/api/v1/circuits/cards?track_name=")));

// a failing request rejects every waiting layout (they can retry when they scroll into view again)
globalThis.fetch = async () => ({ ok: false, status: 500, statusText: "boom", json: async () => ({ detail: "boom" }) });
await assert.rejects(createCardLoader(1).load("Track 1"), /Something went wrong on the server/);

console.log("V105_CIRCUIT_CARDS-OK");
