// V1.0.6 WP-4: the leaderboard page — filters in a folding box that names the active choice, car column in class view.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/leaderboard" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
localStorage.setItem("garage16_lang", "en");

globalThis.fetch = async (url) => {
  const u = new URL(url, "http://x");
  const json = (body) => ({ ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) });
  if (u.pathname === "/api/v1/public/catalog/venues") return json([{ venue: "Monza", lap_count: 5, layouts: [{ track_name: "Monza", lap_count: 5 }] }]);
  if (u.pathname === "/api/v1/public/leaderboards/default") return json({ track_name: "Monza", car_class: "Hypercar", drivers: 2, laps: 5, source: "busiest" });
  if (u.pathname === "/api/v1/public/catalog/class-options") return json([{ name: "GT3", lap_count: 0 }, { name: "Hypercar", lap_count: 5 }]);
  if (u.pathname === "/api/v1/public/catalog/cars") return json(["963"]);
  if (u.pathname.startsWith("/api/v1/public/leaderboards/class/")) {
    return json([{ driver_id: 1, driver_name: "A", lap_time: 90.5, sector_times: [30, 30, 30.5], is_valid: true, uploaded_at: "2026-09-28T10:00:00", lap_id: 5, car_model: "Porsche 963", car_name: "Porsche 963 #5" }]);
  }
  return { ok: false, status: 404, json: async () => ({ detail: "unexpected" }), text: async () => "" };
};
const { renderLeaderboard } = await import("../../web/js/pages/leaderboard.js");
const root = document.getElementById("root");
await renderLeaderboard(root);
await new Promise((r) => setTimeout(r, 80));

const box = root.querySelector("details.board-filterbox");
assert.ok(box, "the filters sit in a <details>");
assert.equal(box.open, true, "wide screen: open");
assert.ok(box.querySelector("summary") && box.querySelector("#venueSelect") && box.querySelector("#periodSelect"), "all filters inside");
assert.equal(box.querySelector(".board-filterbox__active").textContent, "Monza · Hypercar", "the active choice is readable when folded");
assert.deepEqual([...root.querySelectorAll("#classSelect option")].map((o) => o.value), ["", "Hypercar"], "a class without laps is not offered");
const heads = [...root.querySelectorAll(".timing-table thead th")].map((th) => th.textContent);
assert.ok(heads.includes("Car"), heads.join("|"));
assert.equal(root.querySelector(".lb-car__model").textContent, "Porsche 963");
assert.equal(root.querySelector(".lb-car__livery").textContent, "Porsche 963 #5");

root.querySelector("#periodSelect").value = "7";
root.querySelector("#periodSelect").dispatchEvent(new dom.window.Event("change"));
await new Promise((r) => setTimeout(r, 60));
assert.equal(box.querySelector(".board-filterbox__active").textContent, "Monza · Hypercar · Last 7 days");
console.log("V106_WP4_BOARD-OK");
