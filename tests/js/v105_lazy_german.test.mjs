// V1.0.5 WP-H — i18n/de.js (122 KB) is loaded only for German: English never fetches it, German has
// it before the first t(); a missing file leaves the page in English instead of breaking it.
import { registerHooks } from "node:module";
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const loaded = [];
registerHooks({
  load(url, context, nextLoad) {
    if (url.includes("/i18n/de.js")) loaded.push(url);
    return nextLoad(url, context);
  },
});

const dom = new JSDOM(`<!doctype html><head></head><body></body>`, { url: "http://localhost/", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
Object.defineProperty(dom.window.navigator, "language", { value: "en-US", configurable: true });
Object.defineProperty(dom.window.navigator, "languages", { value: ["en-US"], configurable: true });

// English: the module loads, initLanguage() does nothing, de.js is never touched
localStorage.setItem("garage16_language", "en");
const i18n = await import("../../web/js/core/i18n.js");
await i18n.initLanguage();
assert.equal(i18n.t("Choose Lap 1"), "Choose Lap 1");
assert.deepEqual(loaded, [], "English never loads de.js");

// German chosen: nothing is loaded before initLanguage(); after it, t() is German
i18n.setLanguage("de");
await i18n.initLanguage();
assert.equal(loaded.length, 1, "German loads de.js exactly once");
assert.equal(i18n.t("Choose Lap 1"), "Runde 1 wählen");
await i18n.initLanguage();
assert.equal(loaded.length, 1, "...and only once");

// the source: no static import of de.js anywhere, main.js waits for the texts before the router
const src = (f) => readFileSync(new URL(`../../web/js/${f}`, import.meta.url), "utf8");
assert.ok(!/^import .*i18n\/de\.js/m.test(src("core/i18n.js")), "i18n.js has no static import of de.js");
const main = src("main.js");
assert.ok(main.indexOf("await initLanguage()") > -1 && main.indexOf("await initLanguage()") < main.indexOf('import("./core/router.js")'),
  "main.js: German texts first, then the router");
assert.ok(!/^import .*router\.js/m.test(main), "the router is imported after the texts are there");

console.log("V105_LAZY_GERMAN-OK");
