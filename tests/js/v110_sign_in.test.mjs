// V1.1 C1/C2: password boxes with a show button; Google, Discord and Steam on the sign-in and sign-up forms; every
// error word of the server with a text in both languages; unfinished sign-ins; Account -> Security; the desktop
// client's code, confirmed only by a click.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><main id="app"></main></body>`, { url: "https://garage16.test/account", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
const asked = [];
dom.window.confirm = (text) => { asked.push(text); return true; };
dom.window.HTMLElement.prototype.scrollIntoView = () => {};

const ALL = [{ id: "google", name: "Google" }, { id: "discord", name: "Discord" }, { id: "steam", name: "Steam" }];
const back = {};
const reset = () => Object.assign(back, {
  providers: ALL, pending: null, me: { driver_id: 7, display_name: "Mika", email: "mika@example.com", email_verified: true },
  identities: { has_password: true, proven: false, linked: [], can_link: ALL }, answers: {},
});
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  const path = new URL(url, "https://garage16.test").pathname.replace("/api/v1/", "");
  const method = init.method || "GET";
  const body = init.body ? JSON.parse(init.body) : undefined;
  calls.push({ call: `${method} ${path}`, body, headers: init.headers });
  const json = (data, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => data });
  const fixed = back.answers[`${method} ${path}`];
  if (fixed) return json(fixed[1], fixed[0]);
  if (path === "auth/providers") return json({ providers: back.providers, client_browser_sign_in: !!back.providers.length });
  if (path === "auth/pending" && method === "GET") return back.pending ? json(back.pending) : json({ detail: "gone", code: "no_pending" }, 404);
  if (path === "auth/identities") return json(back.identities);
  if (path === "accounts/me" && method === "GET") return json(back.me);
  if (path === "accounts/login") return json({ driver_id: 7, display_name: "Mika", email_verified: true });
  if (path === "public/legal") return json({ registration: "open", min_age: 16 });
  if (path === "accounts/devices" || path === "accounts/sessions") return json([]);
  if (path === "accounts/discord") return json({ linked: false });
  if (path === "accounts/llm") return json({ allowed: false, mode: "selected", keys: [], max_keys: 3 });
  return json({ detail: `unexpected ${path}` }, 404);
};
const settle = (ms = 40) => new Promise((r) => setTimeout(r, ms));

const { store } = await import("../../web/js/core/state.js");
const i18n = await import("../../web/js/core/i18n.js");
const signIn = await import("../../web/js/core/sign_in.js");
const { renderAccount } = await import("../../web/js/pages/account.js");
const { renderResetPassword } = await import("../../web/js/pages/reset_password.js");
const left = [];
signIn.hooks.go = (address) => left.push(address);

const app = document.getElementById("app");
const q = (s) => app.querySelector(s);
const all = (s) => [...app.querySelectorAll(s)];
const text = (s = null) => (s ? q(s) : app).textContent.replace(/\s+/g, " ");
const button = (label, root = app) => [...root.querySelectorAll("button")].find((b) => b.textContent === label);
const sent = (call) => calls.filter((c) => c.call === call);
const type = (id, value) => { q(`#${id}`).value = value; };
const click = async (node) => { assert.ok(node, "button exists"); node.click(); await settle(); };
const submit = async (form) => { form.dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true })); await settle(); };
const draw = async (address = "/account", session = null) => {
  dom.window.history.replaceState(null, "", address);
  if (session) store.setSession(session); else store.signOut();
  app.innerHTML = ""; calls.length = 0; left.length = 0; asked.length = 0; signIn.forgetAsked();
  await renderAccount(app); await settle();
};
const COOKIE = { driverId: 7, displayName: "Mika", viaCookie: true };
reset();

// ---------------------------------------------------------------- C1: password boxes
const checkBox = async (id, autocomplete) => {
  const input = q(`#${id}`);
  assert.equal(input.type, "password", `${id} hidden by default`);
  assert.equal(input.getAttribute("autocomplete"), autocomplete, `${id} autocomplete unchanged`);
  const toggle = input.parentElement.querySelector("button");
  assert.equal(toggle.type, "button");
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.ok(toggle.getAttribute("aria-label").startsWith("Show"), toggle.getAttribute("aria-label"));
  toggle.click();
  assert.equal(input.type, "text");
  assert.equal(toggle.getAttribute("aria-pressed"), "true");
  toggle.click();
  assert.equal(input.type, "password");
};
await draw();
for (const [id, auto] of [["loginPw", "current-password"], ["signupPw", "new-password"], ["signupPw2", "new-password"], ["regSecret", null], ["authToken", null]]) {
  await checkBox(id, auto);
}
assert.equal(all("input[type=password]").length, all(".pw-row").length, "no password box without the button");
// sending hides it again
const show = (id) => q(`#${id}`).parentElement.querySelector("button").click();
type("loginEmail", "mika@example.com"); type("loginPw", "secret secret");
show("loginPw");
await click(button("Sign in", q(".card")));
assert.equal(q("#loginPw").type, "password", "hidden again when sent");
assert.equal(localStorage.getItem("lmu_garage_session").includes("secret"), false);
await draw();
show("signupPw"); show("signupPw2");
await click(button("Create account"));                       // even when the form is not complete yet
assert.ok(all("#signupPw, #signupPw2").every((i) => i.type === "password"));
app.innerHTML = "";
await renderResetPassword(app, "tok");
await checkBox("newPw", "new-password"); await checkBox("newPwConfirm", "new-password");
show("newPw"); type("newPw", "aaaaaaaaaaaa"); type("newPwConfirm", "b");
await click(button("Set new password"));
assert.equal(q("#newPw").type, "password");
await draw("/account", COOKIE);
await checkBox("pwCurrent", "current-password"); await checkBox("pwNew", "new-password");
show("pwNew"); type("pwEmail", "mika@example.com"); type("pwNew", "a long new password");
await submit(q("#pwNew").closest("form"));
assert.equal(q("#pwNew").type, "password");

// ---------------------------------------------------------------- nothing set up: as before
reset(); back.providers = []; back.identities = { has_password: true, proven: false, linked: [], can_link: [] };
await draw();
assert.equal(q(".sso"), null);
assert.equal(q(".pending-card"), null);
await draw("/account", COOKIE);
assert.equal(q("#waysCard").hidden, true);
reset(); back.answers["GET auth/providers"] = [404, { detail: "Not Found" }];          // a server before 1.1
back.answers["GET auth/identities"] = [404, { detail: "Not Found" }];
await draw();
assert.equal(q(".sso"), null);
await draw("/account", COOKIE);
assert.equal(q("#waysCard").hidden, true);

// ---------------------------------------------------------------- the buttons
reset();
await draw();
const links = all(".sso a");
assert.deepEqual(links.map((a) => a.textContent), ["Sign in with Google", "Sign in with Discord", "Sign in with Steam",
  "Sign up with Google", "Sign up with Discord", "Sign up with Steam"]);
assert.equal(links[0].getAttribute("href"), "/api/v1/auth/google/start?return_to=%2Faccount%3Fauth%3Dsigned_in");
assert.equal(all(".sso img, .sso script, script[src]").length, 0, "no foreign scripts, no logos");
reset(); back.providers = [ALL[1]];
dom.window.pywebview = {};
await draw();
assert.deepEqual(all(".sso a").map((a) => a.dataset.provider), ["discord", "discord"]);
back.providers = ALL;
await draw();
assert.ok(!all(".sso a").some((a) => a.dataset.provider === "google"), "Google refuses embedded windows");
assert.ok(text(".sso").includes("normal browser"));
delete dom.window.pywebview;

// ---------------------------------------------------------------- every error word, in both languages
const WORDS = ["cancelled", "state", "unavailable", "refused", "locked", "too_many", "already_linked", "provider_linked",
  "discord_mismatch", "session", "wrong_account", "no_pending", "existing_account", "wrong_code", "code_ended", "name_taken",
  "other_account", "reauth_required", "no_mailbox", "mail_failed", "wrong_password", "last_way", "not_linked",
  "session_required", "unknown_code", "email_not_verified", "terms_required"];
const generic = signIn.errorText("nonsense", "google");
const english = WORDS.map((w) => signIn.errorText(w, "google"));
assert.ok(english.every((s) => s && s !== generic && !s.includes("{")), "a text of its own for each");
i18n.setLanguage("de"); await i18n.initLanguage();
const german = WORDS.map((w) => signIn.errorText(w, "google"));
german.forEach((s, n) => assert.notEqual(s, english[n], `${WORDS[n]} in German`));
i18n.setLanguage("en");
await draw("/account?auth_error=cancelled&provider=discord");
assert.ok(text().includes("The sign-in with Discord was cancelled."));
assert.equal(window.location.search, "", "taken out of the address");
await draw("/account?auth_error=%3Cimg%20src%3Dx%3E&provider=%3Cb%3Eevil%3C%2Fb%3E");
assert.ok(text().includes("The sign-in did not work."));
assert.ok(!text().includes("evil") && !q("img"), "nothing from the address is shown");
await draw("/account?auth_error=already_linked&provider=google&purpose=link", COOKIE);
assert.ok(text(".notice--error").includes("already linked to another Garage16 driver"));

// ---------------------------------------------------------------- back from a service, signed in
reset();
await draw("/account?auth=signed_in");
assert.equal(store.getSession().driverId, 7);
assert.equal(store.getSession().viaCookie, true);
assert.equal(window.location.pathname, "/dashboard");
// an unfinished sign-up lying around does not catch a driver who signed in
reset(); back.pending = { stage: "signup", provider: "steam" };
await draw("/account?auth=signed_in");
assert.equal(window.location.pathname, "/dashboard");
reset(); back.pending = { stage: "existing_account", provider: "steam" };
await draw("/account?auth=signed_in");
assert.equal(window.location.search, "?auth=pending&provider=steam");
// a pasted auth token: nothing to change the ways in with
reset();
await draw("/account", { driverId: 7, displayName: "Mika", authToken: "tok" });
assert.equal(q("#waysCard").hidden, true);
assert.equal(sent("GET auth/identities").length, 0);
reset(); back.answers["GET accounts/me"] = [401, { detail: "no" }];
await draw("/account?auth=signed_in");
assert.equal(store.isSignedIn(), false);
assert.ok(text().includes("The sign-in did not work."));

// ---------------------------------------------------------------- finishing a new account (Steam: with an email)
reset(); back.pending = { stage: "signup", provider: "steam", email: null, email_needed: true, display_name: "Racer", code_possible: false, code_sent: false, expires_in: 1800 };
await draw("/account?auth=pending&provider=steam");
assert.ok(q(".pending-card") && q(".signup-card").hidden && q(".card").closest("#app"));
assert.equal(q("#pendingName").value, "Racer");
const form = () => q(".pending-card form");
await submit(form());
assert.ok(text().includes("Please enter your email address."));
type("pendingEmail", "racer@example.com");
await submit(form());
assert.ok(text().includes("Please confirm your age."));
q("#pendingAge").checked = true; q("#pendingTerms").checked = true;
back.answers["POST auth/pending/signup"] = [409, { detail: "That driver name is already taken — please choose another one." }];
await submit(form());
assert.ok(text(".pending-card").includes("already taken"));
back.answers["POST auth/pending/signup"] = [200, { status: "code_sent" }];
back.pending = { ...back.pending, stage: "code", email: "racer@example.com" };
await submit(form());
assert.deepEqual(sent("POST auth/pending/signup").at(-1).body, { display_name: "Racer", email: "racer@example.com", accept_terms: true, confirm_min_age: true });
assert.ok(text(".pending-card").includes("We sent a code to racer@example.com"));
assert.equal(q("#pendingCode").getAttribute("autocomplete"), "one-time-code");
back.answers["POST auth/pending/code"] = [400, { detail: "x", code: "wrong_code" }];
type("pendingCode", "ABCD-EFGH");
await submit(form());
assert.ok(text(".pending-card").includes("That code is not right."));
// a mistyped address: back to the form
await click(button("Change email or send a new code"));
assert.equal(q("#pendingEmail").value, "racer@example.com");
assert.equal(q("#pendingCode"), null);
await draw("/account?auth=pending&provider=steam");
type("pendingCode", "ABCD-EFGH");
back.answers["POST auth/pending/code"] = [200, { status: "signed_in", created: true, driver_id: 9, display_name: "Racer" }];
await submit(form());
assert.equal(store.getSession().driverId, 9);
assert.equal(window.location.pathname + window.location.search, "/setup?welcome=1");

// ---------------------------------------------------------------- an account exists already: never joined silently
reset(); back.pending = { stage: "existing_account", provider: "google", email: "mika@example.com", email_needed: false, code_possible: true, code_sent: false, expires_in: 1800 };
await draw("/account?auth=pending&provider=google");
assert.ok(text(".pending-card").includes("There is already a Garage16 account"));
assert.ok(text(".pending-card").includes("also ends the account's password"));
assert.ok(!q("#loginPw").closest(".card").hidden && q(".signup-card").hidden, "sign in the usual way below");
assert.equal(sent("POST auth/pending/link").length + sent("POST auth/pending/send-code").length, 0);
// the usual way: password, then the question
type("loginEmail", "mika@example.com"); type("loginPw", "secret secret");
await click(button("Sign in", q("#loginPw").closest(".card")));
assert.equal(window.location.search, "?auth=pending&provider=google");
app.innerHTML = ""; calls.length = 0; await renderAccount(app); await settle();
assert.equal(sent("POST auth/pending/link").length, 0, "only on a click");
back.answers["POST auth/pending/link"] = [200, { status: "signed_in", linked: true, driver_id: 7, display_name: "Mika" }];
await click(button("Link Google to the account you are signed in to"));
assert.equal(window.location.search, "?auth=linked&provider=google");
// the other way: a code to the mailbox; then leaving it
await draw("/account?auth=pending&provider=google");
back.answers["POST auth/pending/send-code"] = [503, { detail: "x", code: "mail_failed" }];
await click(button("Send code"));
assert.ok(text(".pending-card").includes("could not be sent"));
back.answers["POST auth/pending/send-code"] = [200, { status: "code_sent" }];
back.pending = { ...back.pending, code_sent: true };
await click(button("Send code"));
assert.ok(q("#pendingCode") && button("Send a new code"));
await click(button("Cancel", q(".pending-card")));
assert.equal(sent("DELETE auth/pending").length, 1);
assert.equal(q(".pending-card"), null);
assert.equal(q(".signup-card").hidden, false);
reset();
await draw("/account?auth=pending&provider=google");
assert.ok(text().includes("This sign-in has expired."));
assert.equal(q(".signup-card").hidden, false);

// ---------------------------------------------------------------- Account -> Security
reset();
back.identities = { has_password: false, proven: false, can_link: [ALL[1]], linked: [
  { provider: "google", name: "Google", linked_at: "2026-12-01T10:00:00", last_used_at: null, available: true, can_unlink: false }] };
await draw("/account", COOKIE);
assert.ok(q("#accountSecurity #waysCard") && !q("#waysCard").hidden);
assert.ok(q('[data-unlink="google"]').disabled);
assert.ok(text("#waysCard").includes("your last way to sign in"));
assert.ok(q('#waysCard [data-reauth="google"]') && !q("#wayPassword"), "no password: confirm at the service");
back.answers["POST auth/google/reauth"] = [200, { url: "https://accounts.google.com/o/x" }];
await click(q('#waysCard [data-reauth="google"]'));
assert.deepEqual(left, ["https://accounts.google.com/o/x"]);
assert.equal(sent("POST auth/google/reauth")[0].body.return_to, "/account?auth=proven#accountSecurity");
back.answers["POST auth/discord/link"] = [403, { detail: "x", code: "reauth_required" }];
await click(q('[data-link="discord"]'));
assert.ok(text("#waysCard").includes("Please confirm that it is you first."));
// deleting an account without a password: first at the service, never by itself
asked.length = 0;
await click(button("Delete account"));
assert.ok(q('#accountData [data-reauth="google"]') && !asked.length && !sent("DELETE accounts/me").length);
back.identities = { ...back.identities, proven: true };
await draw("/account?auth=proven#accountData", COOKIE);
assert.ok(text().includes("Confirmed. For the next ten minutes"));
assert.equal(window.location.search + window.location.hash, "#accountData");
assert.equal(sent("DELETE accounts/me").length, 0, "the driver presses delete again himself");
// setting a password later
back.identities = { ...back.identities, proven: false };
back.answers["POST accounts/set-password"] = [403, { detail: "x", code: "reauth_required" }];
await draw("/account", COOKIE);
type("pwEmail", "mika@example.com"); type("pwNew", "a long new password");
await submit(q("#pwNew").closest("form"));
assert.ok(q('#accountProfile [data-reauth="google"]'));
// with a password: it is asked for; a wrong one does not sign out
reset();
back.identities = { has_password: true, proven: false, can_link: [ALL[1]], linked: [
  { provider: "google", name: "Google", linked_at: "2026-12-01T10:00:00", last_used_at: "2026-12-02T10:00:00", available: true, can_unlink: true }] };
await draw("/account", COOKIE);
await click(q('[data-link="discord"]'));
assert.ok(text("#waysCard").includes("Enter your current password first.") && !sent("POST auth/discord/link").length);
back.answers["POST auth/discord/link"] = [401, { detail: "x", code: "wrong_password" }];
type("wayPassword", "wrong"); await click(q('[data-link="discord"]'));
assert.ok(text("#waysCard").includes("Current password is incorrect.") && store.isSignedIn());
back.answers["POST auth/discord/link"] = [200, { url: "javascript:alert(1)" }];
type("wayPassword", "right"); await click(q('[data-link="discord"]'));
assert.equal(left.length, 0, "only a web address is followed");
back.answers["DELETE auth/google/link"] = [200, { status: "unlinked" }];
type("wayPassword", "right"); await click(q('[data-unlink="google"]'));
assert.deepEqual(sent("DELETE auth/google/link")[0].body, { current_password: "right" });
assert.ok(text("#waysCard").includes("Google is no longer linked."));

// ---------------------------------------------------------------- the desktop client's code: typed, never filled in
reset();
await draw("/account#connect=ABCD-EFGH");                       // a link somebody made up
assert.equal(window.location.hash, "");
assert.ok(text().includes("A Garage16 client wants to connect.") && !app.innerHTML.includes("ABCD"));
assert.ok(all(".sso a")[0].getAttribute("href").endsWith(encodeURIComponent("/account?auth=signed_in#connect")));
back.answers["POST auth/client/lookup"] = [200, { code: "ABCD-EFGH", device_name: "<b>RIG</b>", client_version: "1.1.0", expires_in: 500, hint: "h" }];
type("loginEmail", "mika@example.com"); type("loginPw", "secret secret");
await click(button("Sign in", q("#loginPw").closest(".card")));
assert.equal(window.location.pathname, "/account");
app.innerHTML = ""; calls.length = 0; await renderAccount(app); await settle();
assert.equal(q("#connectCode").value, "", "the driver has to read it off his client");
assert.ok(!sent("POST auth/client/lookup").length && !button("Confirm and connect"), "a link alone leads to no button that connects");
await submit(q(".connect-card form"));
assert.ok(text(".connect-card").includes("Please enter the code.") && !sent("POST auth/client/lookup").length);
type("connectCode", " abcd efgh "); await submit(q(".connect-card form"));
assert.deepEqual(sent("POST auth/client/lookup")[0].body, { code: "abcd efgh" });
assert.equal(text("[data-code]"), "ABCD-EFGH");
assert.ok(text(".connect-card").includes("Name given by the PC: <b>RIG</b>") && !q(".connect-card b"), "the PC's name is text");
assert.ok(text(".connect-card").includes("Only confirm if you started this yourself"));
assert.equal(sent("POST auth/client/approve").length, 0, "never confirmed by itself");
back.answers["POST auth/client/approve"] = [409, { detail: "x", code: "terms_required" }];
await click(button("Confirm and connect"));
assert.ok(text(".connect-card").includes("accept the current terms"));
back.answers["POST auth/client/approve"] = [200, { status: "approved" }];
await click(button("Confirm and connect"));
assert.ok(text(".connect-card").includes("Connected.") && signIn.clientAsks() === false);
// back from a service, and a reload
await draw("/account?auth=signed_in#connect");
app.innerHTML = ""; await renderAccount(app); await settle();
back.answers["POST auth/client/deny"] = [200, { status: "denied" }];
type("connectCode", "ABCD-EFGH"); await submit(q(".connect-card form"));
await click(button("Reject"));
assert.ok(text(".connect-card").includes("Nothing was connected."));
back.answers["POST auth/client/lookup"] = [404, { detail: "x", code: "unknown_code" }];
await draw("/account#connect", COOKIE);
type("connectCode", "ZZZZ-ZZZZ"); await submit(q(".connect-card form"));
assert.ok(text(".connect-card").includes("unknown or has expired") && q("#connectCode") && !button("Confirm and connect"), "he can type it again");
await click(button("Cancel", q(".connect-card")));
assert.ok(!q(".connect-card") && !signIn.clientAsks());

// ---------------------------------------------------------------- a wrong password ends no session (review M4)
reset();
await draw("/account", COOKIE);
back.answers["POST accounts/set-password"] = [401, { detail: "Current password is incorrect.", code: "wrong_password" }];
type("pwEmail", "mika@example.com"); type("pwCurrent", "wrong"); type("pwNew", "a new password");
await submit(q("#pwNew").closest("form"));
assert.ok(text().includes("Current password is incorrect.") && !text().includes("Session expired") && store.isSignedIn());
back.answers["POST accounts/set-password"] = [401, { detail: "Session expired or invalid — sign in again." }];
await submit(q("#pwNew").closest("form"));
assert.ok(!store.isSignedIn(), "a session that really ended still counts as ended");
await draw("/account", COOKIE);
back.answers["DELETE auth/google/link"] = [401, { detail: "Session expired or invalid — sign in again." }];
const { api } = await import("../../web/js/core/api.js");
await assert.rejects(api.unlinkProvider("google", "pw"), /Session expired/);
assert.ok(!store.isSignedIn());
back.answers["POST accounts/change-password"] = [401, { detail: "x", code: "wrong_password" }];
store.setSession(COOKIE);
await assert.rejects(api.changePassword("a", "b"), (e) => e.code === "wrong_password");
assert.ok(store.isSignedIn());
await draw("/account");
back.answers["POST accounts/login"] = [401, { detail: "Invalid email or password." }];
type("loginEmail", "mika@example.com"); type("loginPw", "wrong");
await click(button("Sign in", q("#loginPw").closest(".card")));
assert.ok(text().includes("Email or password is wrong.") && !text().includes("Session expired"));

// ---------------------------------------------------------------- the bot knows this Discord account as somebody else's
reset();
back.pending = { stage: "existing_account", provider: "discord", email_needed: false, code_possible: true, bot_link: true, code_sent: false, expires_in: 900 };
await draw("/account?auth=pending&provider=discord");
assert.ok(text(".pending-card").includes("/unlink"));

// ---------------------------------------------------------------- password reset: the PCs are the driver's choice
app.innerHTML = ""; calls.length = 0;
back.answers["POST accounts/password-reset/confirm"] = [200, { status: "ok" }];
await renderResetPassword(app, "tok");
assert.equal(q("#resetEverything").checked, false);
type("newPw", "a new password"); type("newPwConfirm", "a new password"); await click(button("Set new password"));
assert.equal(sent("POST accounts/password-reset/confirm")[0].body.end_all_access, false);
back.answers["POST accounts/password-reset/confirm"] = [200, { status: "all_access_ended" }];
q("#resetEverything").checked = true; await click(button("Set new password"));
assert.equal(sent("POST accounts/password-reset/confirm")[1].body.end_all_access, true);
assert.ok(text().includes("had never been confirmed") && text().includes("the Discord bot, connected PCs"));
back.answers["POST accounts/password-reset/confirm"] = [200, { status: "ok" }];
app.innerHTML = ""; await renderResetPassword(app, "tok");
assert.ok(text(".check-row").includes("unlink Google, Discord, Steam and the Discord bot, disconnect all PCs and end all AI keys"));
q("#resetEverything").checked = true; await click(button("Set new password"));
assert.ok(text().includes("bot were unlinked, all PCs disconnected"));

console.log("V110_SIGN_IN-OK");
process.exit(0);
