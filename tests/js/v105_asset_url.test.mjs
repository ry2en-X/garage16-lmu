// V1.0.5 WP-H — the landing page's screenshots come from the release folder /v/<version>/ (cached
// for a year) instead of the unversioned /img/ path (no-cache: asked again on every visit).
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><script src="/v/1.0.5/config.js"></script></body>`, { url: "http://localhost/" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
const { assetUrl } = await import("../../web/js/core/api.js");
assert.equal(assetUrl("img/screens/laptime.webp"), "/v/1.0.5/img/screens/laptime.webp");
assert.equal(assetUrl("/img/screens/laptime.webp"), "/v/1.0.5/img/screens/laptime.webp");
dom.window.document.querySelector("script").setAttribute("src", "https://garage16.de/v/abc123def456/config.js");
assert.equal(assetUrl("img/x.webp"), "/v/abc123def456/img/x.webp");
dom.window.document.querySelector("script").remove();
assert.equal(assetUrl("img/x.webp"), "/img/x.webp", "no versioned script on the page: the plain path");
const landing = (await import("node:fs")).readFileSync(new URL("../../web/js/pages/landing.js", import.meta.url), "utf8");
assert.ok(!landing.includes("`/img/screens/"), "the landing page no longer links the unversioned path");
console.log("V105_ASSET_URL-OK");
