// V1.0.5 WP-H — the footer takes the server version and links from the page's <meta> tags and only
// asks /api/v1/public/stats when the page carries none.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

function setup(head) {
  const dom = new JSDOM(`<!doctype html><head>${head}</head><body><footer id="siteFooter"></footer></body>`, { url: "http://localhost/" });
  globalThis.window = dom.window;
  globalThis.document = dom.window.document;
  globalThis.localStorage = dom.window.localStorage;
  globalThis.sessionStorage = dom.window.sessionStorage;
  Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
  dom.window.GARAGE16_API_BASE_URL = "";
  dom.window.localStorage.setItem("garage16_language", "en");
}
const fetched = [];
globalThis.fetch = async (url) => {
  fetched.push(String(url));
  return { ok: true, status: 200, statusText: "OK", json: async () => ({ server_version: "9.9.9", links: { releases: null, discord: null } }) };
};

setup(`<meta name="garage16-version" content="1.2.3"><meta name="garage16-links" content="{&quot;releases&quot;:&quot;https://example.org/r&quot;,&quot;discord&quot;:null}">`);
const { startFooter, embeddedInfo } = await import("../../web/js/core/footer.js");
const info = await startFooter();
assert.equal(fetched.length, 0, "version in the page -> no request");
assert.equal(info.server_version, "1.2.3");
const footer = document.getElementById("siteFooter");
assert.ok(footer.textContent.includes("1.2.3"), "version shown");
assert.ok(footer.querySelector('[data-external="releases"]'), "release link from the page");
assert.equal(footer.querySelector('[data-external="discord"]'), null);

// no (or half) information in the page: fall back to /public/stats
for (const head of [``, `<meta name="garage16-version" content="1.2.3"><meta name="garage16-links" content="">`,
  `<meta name="garage16-version" content=""><meta name="garage16-links" content="{}">`,
  `<meta name="garage16-version" content="1"><meta name="garage16-links" content="not json">`]) {
  setup(head);
  assert.equal(embeddedInfo(document), null, head);
}
setup(``);
await startFooter();
assert.equal(fetched.length, 1);
assert.ok(fetched[0].endsWith("/api/v1/public/stats"));
assert.ok(document.getElementById("siteFooter").textContent.includes("9.9.9"));

console.log("V105_FOOTER_VERSION-OK");
