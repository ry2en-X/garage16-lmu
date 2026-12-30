// V1.0.9 — the driver search: one module for the menu, the page "Drivers", the team invite and the compare picker.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body>
<nav id="pitwall" class="open"><div id="navSearchSlot"></div><div id="navLinks"></div><div id="langSwitchSlot"></div><span id="statusDot"></span><span id="statusText"></span></nav>
<main id="app"></main><footer id="siteFooter"></footer></body>`, { url: "http://localhost/drivers", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const HITS = [
  { driver_id: 2, display_name: "Nina", teams: [{ team_id: 1, name: "Night Shift" }], last_track: "Autodromo Nazionale Monza", last_track_display: "Monza" },
  { driver_id: 3, display_name: "Nino", teams: [], last_track: null, last_track_display: null },
];
const calls = [];
let slow = null;   // a search whose answer is held back
globalThis.fetch = async (url, options = {}) => {
  const u = new URL(url, "http://x");
  const json = (body) => ({ ok: true, status: 200, json: async () => body });
  calls.push(`${options.method || "GET"} ${u.pathname}${u.search}`);
  if (u.pathname === "/api/v1/drivers/search") {
    const q = u.searchParams.get("q") || "";
    if (q === "old") await new Promise((r) => { slow = r; });
    if (!q) return json({ results: [HITS[1]], has_more: true });
    if (q === "zz") return json({ results: [], has_more: false });
    return json({ results: HITS, has_more: false });
  }
  if (u.pathname.endsWith("/catalog/venues")) return json([]);
  return json({});
};
const wait = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const searches = () => calls.filter((c) => c.includes("/drivers/search"));
const type = (input, value) => { input.value = value; input.dispatchEvent(new dom.window.Event("input")); };
const key = (input, name) => input.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true }));

const { createDriverSearch, DEBOUNCE_MS } = await import("../../web/js/core/driver_search.js");
const { store } = await import("../../web/js/core/state.js");
store.setSession({ driverId: 1, displayName: "Me", viaCookie: true });

// --- the combobox
const picked = [];
const submitted = [];
const search = createDriverSearch({ onPick: (h) => picked.push(h.driver_id), onSubmit: (text) => submitted.push(text) });
document.body.appendChild(search.root);
const { input } = search;
const list = search.root.querySelector('[role="listbox"]');
assert.equal(input.getAttribute("role"), "combobox");
assert.equal(input.getAttribute("aria-controls"), list.id);
type(input, "n");
await wait(DEBOUNCE_MS + 60);
assert.equal(searches().length, 0, "one letter asks nothing");
type(input, "ni"); type(input, "nin");
await wait(DEBOUNCE_MS + 60);
assert.equal(searches().length, 1, "one request after typing stops");
assert.ok(searches()[0].includes("q=nin") && searches()[0].includes("limit=10"));
assert.equal(input.getAttribute("aria-expanded"), "true");
assert.equal(list.children.length, 2);
assert.ok(list.children[0].textContent.includes("Night Shift · Monza"));
key(input, "ArrowDown");
assert.equal(input.getAttribute("aria-activedescendant"), list.children[0].id);
key(input, "ArrowUp");
assert.equal(input.getAttribute("aria-activedescendant"), list.children[1].id, "wraps round");
assert.equal(list.children[1].getAttribute("aria-selected"), "true");
key(input, "Enter");
assert.deepEqual(picked, [3]);
assert.equal(input.getAttribute("aria-expanded"), "false");
type(input, "nin");
await wait(DEBOUNCE_MS + 60);
list.children[0].click();   // a tap
assert.deepEqual(picked, [3, 2]);
type(input, "nin");
await wait(DEBOUNCE_MS + 60);
key(input, "Escape");
assert.equal(input.getAttribute("aria-expanded"), "false");
assert.equal(input.value, "nin");
key(input, "Escape");
assert.equal(input.value, "", "a second Escape empties the box");
type(input, "exact name");
key(input, "Enter");
assert.deepEqual(submitted, ["exact name"]);
type(input, "zz");
await wait(DEBOUNCE_MS + 60);
assert.equal(search.root.querySelector('[role="status"]').textContent, "No driver found.");

// --- an answer that comes too late is thrown away
type(input, "old");
await wait(DEBOUNCE_MS + 60);
type(input, "new");
await wait(DEBOUNCE_MS + 60);
const shown = list.textContent;
slow();
await wait();
assert.equal(list.textContent, shown);
assert.equal(input.getAttribute("aria-expanded"), "true");

// --- the page "Drivers": recently active, then a search
const { renderDrivers } = await import("../../web/js/pages/drivers.js");
const { app } = await import("./live_app.mjs");
await renderDrivers(app);
await wait();
assert.ok(app.textContent.includes("Recently active"));
assert.equal(app.querySelector("a.driver-row").getAttribute("href"), "/driver/nino");
assert.ok(app.querySelector('[data-more="drivers"]'));
type(app.querySelector("#driversQuery"), "ni");
await wait(DEBOUNCE_MS + 60);
assert.equal(app.querySelectorAll("a.driver-row").length, 2);
assert.ok(app.textContent.includes("Search results"));
assert.equal(dom.window.location.search, "?q=ni");

// --- signed out: no search box, no request; the page asks to sign in
const { startRouter } = await import("../../web/js/core/router.js");
store.signOut();
calls.length = 0;
startRouter();
await wait(80);
assert.equal(document.getElementById("navSearchSlot").childElementCount, 0);
assert.ok(app.textContent.includes("Sign in to find drivers."));
assert.equal(searches().length, 0);
store.setSession({ driverId: 1, displayName: "Me", viaCookie: true });
assert.ok(document.querySelector("#navSearchSlot input[role=combobox]"), "signed in: the box is in the menu");
console.log("V109_DRIVER_SEARCH-OK");
process.exit(0);
