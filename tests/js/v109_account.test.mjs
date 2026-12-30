// V1.0.9 — the account page: a short overview (what is missing leads to its section), the sections
// Profile, My PCs, Connections, Security, Data and privacy in this order, every old function still
// there, jump marks (also when content arrives late), one failed request does not blank the page,
// and no more requests than before.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><main id="app"></main></body>`, { url: "http://localhost/account#accountData", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.confirm = () => true;
const scrolled = [];
dom.window.HTMLElement.prototype.scrollIntoView = function scrollIntoView() { scrolled.push(this.id); };

const back = {
  me: { driver_id: 7, display_name: "Mika", email: "mika@example.com", email_verified: false },
  devices: [], linked: false, sessions: [
    { id: 1, is_current: true, created_at: "2026-12-01T10:00:00", user_agent: "Firefox" },
    { id: 2, is_current: false, created_at: "2026-12-02T10:00:00", user_agent: "Old phone" }],
  llm: { allowed: false, mode: "selected", keys: [], max_keys: 3 }, fail: new Set(), hold: null,
};
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  const p = new URL(url, "http://x").pathname.replace("/api/v1/accounts/", "");
  const method = init.method || "GET";
  calls.push(`${method} ${p}`);
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => body });
  if (back.fail.has(p)) return json({ detail: `boom ${p}` }, 500);
  if (p === "me" && method === "PATCH") { back.me = { ...back.me, display_name: JSON.parse(init.body).display_name }; return json(back.me); }
  if (p === "me") return json(back.me);
  if (p === "devices") { if (back.hold) await back.hold; return json(back.devices); }
  if (p === "devices/5" && method === "DELETE") { back.devices = []; return json({ status: "revoked" }); }
  if (p === "discord" && method === "DELETE") { back.linked = false; return json({ status: "unlinked" }); }
  if (p === "discord") return json({ linked: back.linked });
  if (p === "llm") return json(back.llm);
  if (p === "me/storage") return json({ used_bytes: 0, limit_bytes: null, laps: 0, groups: [], tracks: [] });
  if (p === "sessions") return json(back.sessions);
  if (p === "/api/v1/auth/identities") return json({ has_password: true, proven: false, linked: [], can_link: [] });
  if (p === "set-password") return json({ status: "ok" });
  return json({ detail: `unexpected ${p}` }, 404);
};
const settle = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const { store } = await import("../../web/js/core/state.js");
const { renderAccount } = await import("../../web/js/pages/account.js");
const app = document.getElementById("app");
const q = (s) => app.querySelector(s);
const text = (s) => q(s).textContent.replace(/\s+/g, " ");
const status = (key) => text(`[data-status="${key}"]`);
const draw = async () => { app.innerHTML = ""; scrolled.length = 0; calls.length = 0; await renderAccount(app); await settle(); };
const button = (label, root = app) => [...root.querySelectorAll("button")].find((b) => b.textContent === label);

// ---------------------------------------------------------------- order, headings, all functions reachable
store.setSession({ driverId: 7, displayName: "Mika", viaCookie: true });
await draw();
assert.deepEqual([...app.querySelectorAll(".account > section")].map((n) => n.id),
  ["accountProfile", "accountPcs", "accountConnections", "accountSecurity", "accountStorage", "accountData"]);
assert.deepEqual([...app.querySelectorAll(".account > section > h2")].map((h) => h.textContent),
  ["Profile", "My PCs", "Connections", "Security", "Storage", "Data and privacy"]);
for (const s of app.querySelectorAll(".account > section")) assert.equal(s.getAttribute("aria-labelledby"), s.querySelector("h2").id);
assert.deepEqual([...app.querySelectorAll(".account-nav a")].map((a) => a.getAttribute("href")),
  ["#accountProfile", "#accountPcs", "#accountConnections", "#accountSecurity", "#accountStorage", "#accountData"]);
assert.equal(q(".account-profile a.btn").getAttribute("href"), "/driver/mika", "my public profile");
assert.ok(button("Sign out", q(".account-profile")));
assert.ok(text(".account-profile").includes("Driver ID 7"));
for (const [where, label] of [["#accountProfile", "Save name"], ["#accountProfile", "Save"], ["#accountProfile", "Resend verification email"],
  ["#accountAdvanced", "Rotate auth token"], ["#accountAdvanced", "Rotate client secret"], ["#accountAdvanced", "Revoke desktop client access"],
  ["#accountConnections", "Generate link code"], ["#accountSecurity", "Sign out"], ["#accountSecurity", "Sign out everywhere"],
  ["#accountData", "Download my data (JSON)"], ["#accountData", "Delete account"]]) {
  assert.ok(button(label, q(where)), `${label} in ${where}`);
}
for (const id of ["driverName", "pwEmail", "pwCurrent", "pwNew"]) assert.ok(q(`#accountProfile #${id}`), id);
assert.ok(q("#accountPcs #devicesCard") && q("#accountPcs details#accountAdvanced"));
assert.ok(q("#accountConnections #llmCard").textContent.includes("Not enabled for your account yet"), "LLM keys only when enabled");
assert.equal(q("#llmKeyName"), null);
assert.equal(q("#accountAdvanced").open, false);
assert.ok(text("#accountProfile").includes("Your other sign-ins end") || text("#accountProfile").includes("your other sign-ins end"));
// V1.1: plus the ways to sign in (nothing set up: nothing of them on the page)
assert.deepEqual([...calls].sort(), ["GET /api/v1/auth/identities", "GET devices", "GET discord", "GET llm", "GET me", "GET me/storage", "GET sessions"], "one request each");
assert.equal(q("#waysCard").hidden, true, "no service set up: Security looks as before");

// ---------------------------------------------------------------- the overview: what is missing
assert.ok(status("email").includes("not confirmed") && status("email").includes("Confirm email"));
assert.ok(status("pcs").includes("none connected") && status("pcs").includes("Connect a PC"));
assert.ok(status("discord").includes("not linked") && status("discord").includes("Link Discord"));
assert.ok(q("#verifyBanner").textContent.includes("mika@example.com"));
// an item leads to its section: opened, focused, without a new drawing (no requests)
calls.length = 0; scrolled.length = 0;
const jump = q('[data-status="pcs"] a');
assert.equal(jump.getAttribute("href"), "#accountPcs");
const click = new dom.window.MouseEvent("click", { bubbles: true, cancelable: true, button: 0 });
jump.dispatchEvent(click);
assert.ok(click.defaultPrevented);
assert.deepEqual(scrolled, ["accountPcs"]);
assert.equal(document.activeElement.textContent, "My PCs");
assert.equal(window.location.hash, "", "an older mark would win after a reload");
assert.deepEqual(calls, []);

// ---------------------------------------------------------------- everything done
back.me = { ...back.me, email_verified: true };
back.devices = [{ id: 5, name: "SIM-RIG", created_at: "2026-12-01T10:00:00", last_used_at: "2026-12-20T10:00:00", client_version: "1.0.9", last_upload_at: "2026-12-20T10:00:00" }];
back.linked = true;
store.setSession({ ...store.getSession() });   // empties the request cache
await draw();
assert.ok(status("email").includes("confirmed") && !status("email").includes("not confirmed"));
assert.ok(status("pcs").includes("1 connected") && status("discord").includes("linked") && !status("discord").includes("not linked"));
assert.equal(app.querySelectorAll(".account-status a").length, 0, "nothing missing, nothing to follow");
assert.equal(q("#verifyBanner"), null);
assert.match(text("#devicesCard"), /Client 1\.0\.9 · last upload /);
// disconnect and unlink: overview and section follow without a reload
q('[data-device="5"]').click();
await settle();
assert.ok(status("pcs").includes("none connected") && text("#devicesCard").includes("No PC connected"));
button("Unlink Discord").click();
await settle();
assert.ok(status("discord").includes("not linked") && button("Generate link code"));
// rename: the overview follows
q("#driverName").value = "Mika H.";
button("Save name").click();
await settle();
assert.ok(text(".account-profile").includes("Mika H."));
assert.equal(q(".account-profile a.btn").getAttribute("href"), "/driver/mika-h");
// a changed password ends the other sign-ins: the list is read again
q("#pwEmail").value = "mika@example.com"; q("#pwCurrent").value = "Old-Password-1"; q("#pwNew").value = "New-Password-1";
back.sessions = back.sessions.slice(0, 1);
button("Save").click();
await settle();
assert.ok(!text("#accountSecurity").includes("Old phone"));

// ---------------------------------------------------------------- confirmed in another tab: seen on return
back.me = { ...back.me, email_verified: false };
store.setSession({ ...store.getSession() });
await draw();
assert.ok(status("email").includes("not confirmed"));
back.me = { ...back.me, email_verified: true };
window.dispatchEvent(new dom.window.Event("focus"));
await settle();
assert.ok(status("email").includes("confirmed") && !status("email").includes("not confirmed"));
assert.equal(q("#verifyBanner"), null);
calls.length = 0;
window.dispatchEvent(new dom.window.Event("focus"));
await settle();
assert.deepEqual(calls, [], "no asking once confirmed");

// ---------------------------------------------------------------- account without email / password
back.me = { ...back.me, email: null, email_verified: false };
store.setSession({ ...store.getSession() });
await draw();
assert.ok(status("email").includes("no email yet") && status("email").includes("Add email and password"));

// ---------------------------------------------------------------- jump marks, also with late content
for (const [hash, open] of [["#accountData", false], ["#accountAdvanced", true], ["#llmCard", false]]) {
  window.history.replaceState(null, "", `/account${hash}`);
  let release;
  back.hold = new Promise((r) => { release = r; });
  app.innerHTML = ""; scrolled.length = 0;
  store.setSession({ ...store.getSession() });
  const done = renderAccount(app);
  assert.equal(scrolled[0], hash.slice(1), `${hash}: at once, before anything has loaded`);
  await settle();
  const before = scrolled.length;
  release(); back.hold = null;
  await done;
  assert.ok(scrolled.length > before, `${hash}: again when the content above has arrived`);
  assert.ok(scrolled.every((id) => id === hash.slice(1)));
  if (open) assert.equal(q("#accountAdvanced").open, true);
}
// the driver scrolls on: the page does not pull back
window.history.replaceState(null, "", "/account#accountData");
let release;
back.hold = new Promise((r) => { release = r; });
app.innerHTML = ""; store.setSession({ ...store.getSession() });
const done = renderAccount(app);
await settle();
window.dispatchEvent(new dom.window.Event("wheel"));
scrolled.length = 0;
release(); back.hold = null;
await done;
assert.deepEqual(scrolled, []);
window.history.replaceState(null, "", "/account");

// ---------------------------------------------------------------- one failed request
for (const failing of ["me", "devices", "discord", "llm", "sessions", "me/storage"]) {
  back.fail = new Set([failing]);
  store.setSession({ ...store.getSession() });
  await draw();
  assert.equal(app.querySelectorAll(".account > section").length, 6, failing);
  assert.equal(app.querySelectorAll(".account-loading").length, 0, `${failing}: nothing keeps loading`);
  assert.ok(button("Delete account") && button("Save name"));
  const errors = [...app.querySelectorAll(".notice--error")].map((n) => n.textContent);
  assert.deepEqual(errors, failing === "me" ? [] : ["Something went wrong on the server. Please try again."], failing);
  const key = { me: "email", devices: "pcs", discord: "discord" }[failing];
  if (key) assert.ok(status(key).includes("not checked"), failing);
}

console.log("V109_ACCOUNT-OK");
process.exit(0);
