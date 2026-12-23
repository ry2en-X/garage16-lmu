// V1.0.9 — "LMP2" without a suffix is LMP2 ELMS: old links with "lmp2" open the ELMS class.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const dom = new JSDOM(`<!doctype html><body><div id="app"></div></body>`, { url: "http://localhost/circuits?class=lmp2", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.HTMLCanvasElement.prototype.getContext = () => null;
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const record = { car_class: "LMP2 ELMS", lap_id: 9, lap_time: 99.5, driver_id: 7, driver_name: "Murat", car_model: "Oreca 07" };
const MONZA = { track_name: "Monza", lap_count: 4, driver_count: 1, classes: [], records: [record] };
globalThis.fetch = async (url) => {
  const p = new URL(url, "http://x").pathname;
  const json = (body) => ({ ok: true, status: 200, json: async () => body });
  if (p.endsWith("/public/circuits")) return json({ venues: [{ venue: "Monza", lap_count: 4, layouts: [MONZA] }], classes: ["Hypercar", "LMP2 WEC", "LMP2 ELMS", "GT3"] });
  if (p.endsWith("/catalog/tracks")) return json(["Monza"]);
  if (p.endsWith("/catalog/class-options")) return json([{ name: "LMP2 ELMS", lap_count: 4 }]);
  if (p.endsWith("/catalog/cars")) return json(["Oreca 07"]);
  return json({ tracks: {} });
};

const { renderCircuits } = await import("../../web/js/pages/circuits.js");
await renderCircuits(document.getElementById("app"));
await new Promise((r) => setTimeout(r, 60));
const pressed = [...document.querySelectorAll('.class-filter button[aria-pressed="true"]')].map((b) => b.value);
assert.deepEqual(pressed, ["lmp2-elms"]);
assert.equal(dom.window.location.search, "?class=lmp2-elms", "the address says what is shown");
assert.ok(!document.querySelector('.class-filter button[value="lmp2"]'));

const { matchRoute } = await import("../../web/js/core/routes.js");
const found = matchRoute("/leaderboard/monza/lmp2");
const query = await found.route.query(found.params, "");
assert.equal(query.get("class"), "LMP2 ELMS");

const css = readFileSync(fileURLToPath(new URL("../../web/css/styles.css", import.meta.url)), "utf8");
assert.ok(!/--class-lmp2:|data-color="lmp2"\]/.test(css), "the colour of the bare LMP2 is gone");
console.log("V109_LMP2-OK");
