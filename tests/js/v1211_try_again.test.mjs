// Every page whose data did not come says so in the visitor's words and has a button to ask again (V1.2.1: only four of them had one).
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const lang = process.argv[2] === "en" ? "en" : "de";
const de = lang === "de";
const dom = new JSDOM(`<!doctype html><html><body><div id="langSwitchSlot"></div><div id="pitwall"></div><main class="panel" id="app" role="main"></main></body></html>`, { url: "http://localhost/", pretendToBeVisual: true });
for (const key of ["window", "document", "localStorage", "sessionStorage", "HTMLElement", "Node", "Event", "CustomEvent"]) globalThis[key] = key === "window" ? dom.window : dom.window[key];
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.location = dom.window.location;
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.scrollTo = () => {};
localStorage.setItem("garage16_language", lang);
localStorage.setItem("garage16_seen_version", "9999");
console.warn = () => {};
console.error = () => {};
const settle = (ms = 25) => new Promise((r) => setTimeout(r, ms));

let down = false;
let answers = {};
const json = (body, status = 200) => ({ ok: status < 400, status, statusText: "Bad Gateway", headers: { get: () => null }, json: async () => { if (body === undefined) throw new Error("no JSON"); return body; } });
globalThis.fetch = async (url) => {
  const path = new URL(url, "http://localhost").pathname.replace("/api/v1/", "");
  if (down) return json(undefined, 502);
  return answers[path] !== undefined ? json(answers[path]) : json({ detail: `unexpected ${path}` }, 404);
};
const { store } = await import("../../web/js/core/state.js");
const router = await import("../../web/js/core/router.js");
const { initLanguage, setLanguage } = await import("../../web/js/core/i18n.js");
setLanguage(lang);
await initLanguage();
await settle(50);
const app = () => document.getElementById("app");
const again = () => [...app().querySelectorAll(".notice--error[role=alert] button")].find((b) => b.textContent === (de ? "Erneut versuchen" : "Try again"));

answers = { "public/legal": {}, "public/stats": {} };
store.setSession({ driverId: 1, displayName: "Alex", viaCookie: true });
router.startRouter();
await settle(80);
down = true;
for (const path of ["/leaderboard", "/circuits", "/stints", "/stints/lap/14", "/dashboard", "/teams", "/analysis/1/vs/2", "/driver/1", "/driver/alex", "/team/red", "/drivers", "/download"]) {
  await Promise.race([router.navigate(path), settle(400)]);
  await settle(120);
  assert.ok(again(), `${path}: no button, but ${app().textContent.replace(/\s+/g, " ").slice(0, 400)}`);
  const words = again().closest(".notice").querySelector("p").textContent;
  assert.ok(words.startsWith(de ? "Der Server ist gerade nicht verfügbar" : "The server is not available"), `${path}: ${words}`);
}

// an address that is wrong is still that, and nothing to try again
down = false;
await Promise.race([router.navigate("/driver/nobody"), settle(400)]);
await settle(60);
assert.ok(!again() && app().textContent.includes(de ? "Seite nicht gefunden" : "Page not found"), app().textContent);

// where the page can ask for its part alone it does, and the error goes
for (const [path, later] of [["/leaderboard", { "public/catalog/venues": [] }], ["/circuits", { "public/circuits": { venues: [], tracks: [], circuits: [] } }], ["/teams", { "teams/mine": [] }]]) {
  down = true;
  await Promise.race([router.navigate("/download"), settle(300)]);
  await Promise.race([router.navigate(path), settle(400)]);
  await settle(120);
  const button = again();
  assert.ok(button, path);
  down = false;
  answers = { ...answers, ...later };
  const { clearApiCache } = await import("../../web/js/core/api.js");
  if (clearApiCache) clearApiCache();
  button.click();
  await settle(150);
  assert.ok(!button.isConnected && !again(), `${path}: still ${app().textContent.replace(/\s+/g, " ").slice(0, 300)}`);
}

// the browser's own words are for whoever builds the page
const { loadError } = await import("../../web/js/core/load_error.js");
const said = (err) => loadError(err).querySelector("p").textContent;
const connection = de ? "Diese Seite konnte nicht geladen werden. Bitte prüfe deine Verbindung und versuche es noch einmal." : "This page could not be loaded. Please check your connection and try again.";
for (const words of ["Failed to fetch dynamically imported module: http://x/v/1/js/pages/stints.js", "error loading dynamically imported module: http://x", "Importing a module script failed."]) assert.equal(said(new TypeError(words)), connection);
const plain = said(new TypeError("Cannot read properties of undefined (reading 'x')"));
assert.ok(plain && !plain.includes("undefined"), plain);
assert.equal(said(new Error("why")), "why", "a reason written for the visitor stays");
let asked = 0;
loadError(new Error("why"), () => { asked += 1; }).querySelector("button").click();
assert.equal(asked, 1);
console.log(`V1211_TRY_AGAIN-OK ${lang}`);
process.exit(0);
