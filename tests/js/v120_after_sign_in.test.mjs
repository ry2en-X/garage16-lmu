// V1.2: a shared link opened without being signed in is where the driver lands after signing in with a password.
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const dom = new JSDOM('<!doctype html><html><body><main id="app"></main></body></html>', { url: "https://garage16.test/analysis/1/vs/2?x=3" });
for (const key of ["window", "document", "HTMLElement", "Node", "Event", "CustomEvent", "sessionStorage", "localStorage"]) globalThis[key] = key === "window" ? dom.window : dom.window[key];
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.location = dom.window.location;
const { renderSignInPrompt, targetAfterSignIn } = await import("../../web/js/pages/auth.js");
const app = document.getElementById("app");
renderSignInPrompt(app);
const link = new URL(app.querySelector("a").getAttribute("href"), "https://garage16.test");
assert.equal(link.pathname, "/account");
assert.equal(targetAfterSignIn(link.search), "/analysis/1/vs/2?x=3");
for (const bad of ["//evil.test/a", "/\\evil.test", "https://evil.test", "/account?x=1", "javascript:alert(1)"]) {
  assert.equal(targetAfterSignIn(`?next=${encodeURIComponent(bad)}`), null, bad);
}
assert.equal(targetAfterSignIn(""), null);
console.log("V120_AFTER_SIGN_IN-OK");
