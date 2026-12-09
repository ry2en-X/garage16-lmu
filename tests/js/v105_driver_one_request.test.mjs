// V1.0.5 — /driver/<name>: the slug lookup brings the profile along (include=profile), the page's own
// profile call takes it from there: one request instead of by-slug -> profile in a row.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/driver/mika", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const calls = [];
globalThis.fetch = async (url) => {
  calls.push(String(url));
  const body = String(url).includes("/by-slug/")
    ? { driver_id: 7, display_name: "Mika", slug: "mika", renamed: false, profile: { driver_id: 7, display_name: "Mika", progress: null } }
    : { driver_id: 7, display_name: "Mika (server)", progress: null };
  return { ok: true, status: 200, statusText: "OK", json: async () => body };
};

const { api } = await import("../../web/js/core/api.js");
const { ROUTES } = await import("../../web/js/core/routes.js").catch(() => ({}));

const found = await api.driverBySlug("mika", "profile");
assert.ok(calls[0].includes("/api/v1/public/drivers/by-slug/mika") && calls[0].includes("include=profile"));
const profile = await api.driverProfile(found.driver_id, "progress");
assert.equal(profile.display_name, "Mika", "the profile from the slug answer is used");
assert.equal(calls.length, 1, "no second request for the profile");
// used once: the next visit asks the server again
const again = await api.driverProfile(7, "progress");
assert.equal(again.display_name, "Mika (server)");
assert.equal(calls.length, 2);
// the route asks for the profile along with the slug
const routesSource = (await import("node:fs")).readFileSync(new URL("../../web/js/core/routes.js", import.meta.url), "utf-8");
assert.match(routesSource, /driverBySlug\(slug, "profile"\)/);
void ROUTES;

console.log("V105_DRIVER_ONE_REQUEST-OK");
