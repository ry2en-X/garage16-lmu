// V1.1.2 — the link in the verification mail confirms nothing by itself; steps that last ask for the password.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><main id="app"></main></body>`, { url: "http://localhost/verify-email", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  calls.push([new URL(url, "http://x").pathname, init.body]);
  return { ok: true, status: 200, statusText: "200", json: async () => ({ status: "ok" }) };
};
const settle = () => new Promise((r) => setTimeout(r, 20));
const app = document.getElementById("app");

const { renderVerifyEmail } = await import("../../web/js/pages/verify_email.js");
await renderVerifyEmail(app, "tok");
await settle();
assert.equal(calls.length, 0, "opening the link must not confirm");
assert.match(app.textContent, /made this Garage16 account yourself/);
app.querySelector("button").click();
await settle();
assert.equal(calls.length, 1);
assert.match(calls[0][1], /tok/);
assert.match(app.textContent, /Email verified/);

const { reauthPrompt } = await import("../../web/js/pages/account_ways.js");
const typed = [];
for (const state of [null, { has_password: true, linked: [] }]) {
  reauthPrompt(app, state, "/account", "text", (password) => typed.push(password));
  app.querySelector("input").value = "secret";
  app.querySelector("form").dispatchEvent(new dom.window.Event("submit", { cancelable: true }));
}
assert.deepEqual(typed, ["secret", "secret"]);
reauthPrompt(app, { has_password: false, linked: [] }, "/account", "text", () => typed.push("x"));
assert.equal(app.querySelector("input"), null, "an account without a password signs in at its service");
console.log("V112_SECURITY-OK");
