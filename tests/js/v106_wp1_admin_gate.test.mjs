// V1.0.6 WP-1 — "Continue" after the admin token must not throw (navigate was not imported since V1.0.4),
// and with a valid token the admin page really appears (tabs, "Forget admin token").
import { JSDOM, VirtualConsole } from "jsdom";
import assert from "node:assert/strict";

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push(String(e && e.message)));
const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/admin", pretendToBeVisual: true, virtualConsole: vc });
for (const k of ["window", "document", "localStorage", "sessionStorage", "history", "location"]) globalThis[k] = dom.window[k];
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");
const { Event } = dom.window;
window.addEventListener("error", (e) => errors.push(String(e.message)));
globalThis.fetch = async () => new Response("[]", { status: 200, headers: { "content-type": "application/json" } });

const { renderAdmin } = await import("../../web/js/pages/admin.js");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 1. gate: type a token, press Continue -> stored, no script error (a reload is not implemented in jsdom: ignored)
const gate = document.getElementById("root");
await renderAdmin(gate);
const input = gate.querySelector("#adminToken");
assert.ok(input, "the token gate is shown");
input.value = "secret-token";
[...gate.querySelectorAll("button")].find((b) => b.textContent.trim() === "Continue").dispatchEvent(new Event("click", { bubbles: true }));
await sleep(30);
assert.equal(sessionStorage.getItem("lmu_garage_admin_token"), "secret-token");
const scriptErrors = errors.filter((m) => !/not implemented/i.test(m));
assert.deepEqual(scriptErrors, [], "no script error after Continue");

// 2. with the token the admin page appears
const page = document.createElement("div");
document.body.appendChild(page);
await renderAdmin(page);
assert.ok([...page.querySelectorAll("button")].some((b) => b.textContent.trim() === "Forget admin token"), "the admin page is built");
assert.ok(page.querySelectorAll("[role=tab], .tabs button, .tab").length >= 5 || page.textContent.includes("Reports"));
// 3. "Forget admin token" also works (the same navigate call)
[...page.querySelectorAll("button")].find((b) => b.textContent.trim() === "Forget admin token").dispatchEvent(new Event("click", { bubbles: true }));
await sleep(30);
assert.equal(sessionStorage.getItem("lmu_garage_admin_token"), null);
assert.deepEqual(errors.filter((m) => !/not implemented/i.test(m)), []);

console.log("V106_WP1_ADMIN_GATE-OK");
