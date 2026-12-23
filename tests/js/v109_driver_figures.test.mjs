// V1.0.9 — the driver page shows uploaded / valid / invalid / in review to everyone, explained behind "?";
// with an older server (no such fields) it shows the official laps as before.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="a"></div><div id="b"></div></body>`, { url: "http://localhost/driver/me" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const base = { driver_id: 1, display_name: "Me", total_laps: 12, tracks_driven: 2, cars_driven: 1, personal_records: [], recent_activity: [], teams: [], progress: null, laps_all: 20, laps_valid: 15 };
let profile = { ...base, laps_accepted: 11, laps_invalid: 6, laps_review: 3 };
globalThis.fetch = async (url) => {
  const p = new URL(url, "http://x").pathname;
  const json = (body) => ({ ok: true, status: 200, json: async () => body });
  if (p.endsWith("/public/drivers/1")) return json(profile);
  if (p.endsWith("/catalog/venues")) return json([]);
  return json({ combos: [], selected: null, days: [] });
};

const { renderDriverProfile } = await import("../../web/js/pages/driver.js");
const a = document.getElementById("a");
await renderDriverProfile(a, 1);
const figures = [...a.querySelectorAll(".driver-stats__laps [data-stat]")].map((n) => [n.dataset.stat, n.firstChild.textContent, n.children[1].textContent]);
assert.deepEqual(figures, [["uploaded", "20", "Uploaded"], ["valid", "11", "Valid"], ["invalid", "6", "Invalid"], ["review", "3", "In review"]]);
assert.ok(!a.textContent.includes("Official laps"));
const help = a.querySelector(".driver-stats__help button");
const text = a.querySelector(".driver-stats__help .help-note__text");
assert.ok(text.hasAttribute("hidden"));
help.click();
assert.ok(!text.hasAttribute("hidden") && text.textContent.includes("A lap in review"));

profile = base;   // an older server
const b = document.getElementById("b");
await renderDriverProfile(b, 1);
assert.ok(b.textContent.includes("Official laps") && b.textContent.includes("20 uploaded · 15 valid"));
assert.ok(!b.querySelector(".driver-stats__laps"));
console.log("V109_DRIVER_FIGURES-OK");
