// V1.0.5 WP-H — the GET cache of core/api.js: identical running GETs share one request, public
// catalog answers are kept for 60 s, changes and sign-out empty the cache, personal answers are never kept.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");
dom.window.localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true }));

const calls = [];
let counter = 0;
globalThis.fetch = async (url, init = {}) => {
  calls.push(`${init.method || "GET"} ${url}`);
  counter += 1;
  const n = counter;
  await new Promise((r) => setTimeout(r, 5));
  return { ok: true, status: 200, statusText: "OK", json: async () => ({ n, list: [1, 2] }) };
};

const { api, clearApiCache } = await import("../../web/js/core/api.js");
const { store } = await import("../../web/js/core/state.js");
const count = (needle) => calls.filter((c) => c.includes(needle)).length;

// 1. concurrent identical GETs: one request, each caller its own copy
const [a, b] = await Promise.all([api.whoami(), api.whoami()]);
assert.equal(count("/accounts/me"), 1, "/accounts/me asked twice at once -> one request");
assert.deepEqual(a, b);
a.list.push(99);
assert.deepEqual(b.list, [1, 2], "callers do not share one object");
// not kept: a later call asks again (personal answer)
await api.whoami();
assert.equal(count("/accounts/me"), 2, "personal answers are not kept");

// 2. public catalog: kept
await api.catalogVenues();
await api.catalogVenues();
assert.equal(count("/public/catalog/venues"), 1, "venues kept");
await api.catalogClassOptions("Fuji");
await api.catalogClassOptions("Fuji");
await api.catalogClassOptions("Monza");
assert.equal(count("class-options"), 2, "kept per parameter");

// 3. 60 s
const realNow = Date.now;
Date.now = () => realNow() + 61_000;
await api.catalogVenues();
Date.now = realNow;
assert.equal(count("/public/catalog/venues"), 2, "after 60 s it is asked again");

// 4. a change empties the cache
await api.catalogVenues();
const before = count("/public/catalog/venues");
await api.createTeam("x");
await api.catalogVenues();
assert.equal(count("/public/catalog/venues"), before + 1, "POST empties the cache");

// 5. sign-out empties the cache
await api.catalogVenues();
const mid = count("/public/catalog/venues");
store.signOut();
await api.catalogVenues();
assert.equal(count("/public/catalog/venues"), mid + 1, "sign-out empties the cache");

// 6. not-public things (leaderboards) are not kept
await api.classLeaderboard("Fuji", "Hypercar");
await api.classLeaderboard("Fuji", "Hypercar");
assert.equal(count("/leaderboards/class/"), 2, "only the catalog is kept");

// 7. an answer that was running while the cache was cleared is not kept
clearApiCache();
const slow = api.catalogVenues("q");
clearApiCache();
await slow;
const n0 = count("venues?q=q");
await api.catalogVenues("q");
assert.equal(count("venues?q=q"), n0 + 1, "stale answer from before a clear is dropped");

console.log("V105_API_CACHE-OK");
