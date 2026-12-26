// V1.1.1: the window after an update (core/whats_new_gate.js, whats_new_dialog.js) and the page of all updates.
// node v111_whats_new.test.mjs de|en
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const lang = process.argv[2] || "de";
const de = lang === "de";
const html = readFileSync(new URL("../../web/index.html", import.meta.url), "utf8").replace(/<script[^>]*><\/script>/g, "");
const dom = new JSDOM(html, { url: "http://localhost/", pretendToBeVisual: true });
const { window } = dom;
const realStorage = window.localStorage;
Object.assign(globalThis, { window, document: window.document, localStorage: realStorage, sessionStorage: window.sessionStorage, Event: window.Event });
Object.defineProperty(globalThis, "navigator", { value: window.navigator, configurable: true });
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
window.GARAGE16_API_BASE_URL = "";
window.scrollTo = () => {};
const scrolled = [];
window.HTMLElement.prototype.scrollIntoView = function () { scrolled.push(this.id); };

let whoami = { terms_required: false };
let answer = null;                    // a promise the whoami request waits for
globalThis.fetch = async (url) => {
  const path = new URL(url, "http://localhost").pathname;
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: "", headers: { get: () => null }, json: async () => body, text: async () => JSON.stringify(body) });
  if (path === "/api/v1/accounts/me") {
    if (answer) await answer;
    return whoami ? json(whoami) : json({ detail: "down" }, 503);
  }
  if (path === "/api/v1/accounts/accept-terms") return json({ status: "ok" });
  if (path === "/api/v1/legal") return json({ min_age: 16 });
  return json({ detail: "not here" }, 404);
};

const settle = (ms = 40) => new Promise((r) => setTimeout(r, ms));
const SEEN = "garage16_seen_version";
const meta = document.querySelector('meta[name="garage16-version"]');
const dialogs = () => [...document.querySelectorAll("[data-whats-new]")];
const text = (n) => n.textContent.replace(/\s+/g, " ").trim();
const button = (n) => n.querySelector("button");

const { setLanguage, initLanguage, showLanguageHint } = await import("../../web/js/core/i18n.js");
setLanguage(lang);
await initLanguage();
const { store } = await import("../../web/js/core/state.js");
const { checkTerms, onTermsSettled } = await import("../../web/js/core/terms_gate.js");
const { ROUTES, matchRoute } = await import("../../web/js/core/routes.js");
const G = await import("../../web/js/core/whats_new_gate.js");
const D = await import("../../web/js/core/whats_new_dialog.js");
const { WHATS_NEW } = await import("../../web/js/core/whats_new_data.js");
const { WHATS_NEW_OLDER } = await import("../../web/js/core/whats_new_older.js");
const ALL = [...WHATS_NEW, ...WHATS_NEW_OLDER];

let route = null;
onTermsSettled(G.showWhatsNewIfDue);
// a fresh page load at `path` with this in the browser's storage
async function visit(path, stored = {}, { version = "1.1.1", keep = false } = {}) {
  dialogs().forEach((n) => n.remove());
  if (!keep) {
    realStorage.clear();
    for (const [key, value] of Object.entries(stored)) realStorage.setItem(key, value);
  }
  meta.setAttribute("content", version);
  route = matchRoute(path).route;
  G.startWhatsNew(() => route);
  await G.showWhatsNewIfDue();
  await settle(5);
  return dialogs();
}
async function go(path) {
  route = matchRoute(path).route;
  await G.showWhatsNewIfDue();
  return dialogs();
}
const KNOWN = { garage16_language: lang };

// ------------------------------------------------------------------ versions
assert.ok(G.compareVersions("1.0.10", "1.0.9") > 0 && G.compareVersions("1.0.3.1", "1.0.3") > 0 && G.compareVersions("1.1.0", "1.1") === 0);

// ------------------------------------------------------------------ first visit ever: nothing, noted silently
assert.equal((await visit("/")).length, 0);
assert.equal(realStorage.getItem(SEEN), "1.1.1");
realStorage.setItem("garage16_language", lang);
assert.equal((await visit("/", {}, { keep: true })).length, 0, "nor on the second visit");
// … also when the first page was the sign-in: signing in later does not make the visitor an old hand
await visit("/account");
realStorage.setItem("lmu_garage_session", "{}");
assert.equal((await visit("/leaderboard", {}, { keep: true })).length, 0);

// ------------------------------------------------------------------ knew Garage16, no key yet: 1.1.1 and 1.1.0
for (const trace of ["garage16_language", "garage16_theme", "lmu_garage_session", "garage16_analysis_layout"]) {
  assert.equal((await visit("/", { [trace]: "x" })).length, 1, trace);
}
assert.equal((await visit("/", { other_site: "x" })).length, 0, "only Garage16's own keys are a trace");
let [win] = await visit("/", KNOWN);
const box = () => dialogs()[0].querySelector('[role="dialog"]');
assert.equal(document.getElementById(box().getAttribute("aria-labelledby")).textContent, de ? "Neu in Garage16 1.1.1" : "New in Garage16 1.1.1");
assert.equal(box().getAttribute("aria-modal"), "true");
const inWindow = WHATS_NEW.find((r) => r.version === "1.1.1").points.filter((p) => p.window);
assert.deepEqual([...win.querySelectorAll("li")].map((li) => li.textContent), inWindow.map((p) => p[lang]));
assert.ok(text(win).includes("1.1.0") && text(win).includes("NASCAR") && /overlays/i.test(text(win)), text(win));
assert.ok(text(win).includes(WHATS_NEW.find((r) => r.version === "1.1.0").summary[lang]));
assert.ok(text(win).includes(de ? "Auch neu seit deinem letzten Besuch" : "Also new since your last visit"));
assert.equal(text(button(win)), de ? "Alles klar" : "Got it");
const all = win.querySelector(".news__all");
assert.deepEqual([text(all), all.getAttribute("href")], [de ? "Alle Updates ansehen" : "See all updates", "/whats-new"]);
assert.equal(win.querySelector(".news__version").getAttribute("href"), "/whats-new#1.1.0");

// ------------------------------------------------------------------ once per version, however it was closed
assert.equal(realStorage.getItem(SEEN), "1.1.1", "noted when it opens, not when it is closed");
button(win).click();
assert.equal(dialogs().length, 0);
assert.equal((await go("/leaderboard")).length, 0);
assert.equal((await visit("/", {}, { keep: true })).length, 0, "second visit");
const opener = document.body.appendChild(document.createElement("button"));
const key = (name, extra = {}) => document.dispatchEvent(new window.KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true, ...extra }));
opener.focus();
await visit("/", KNOWN);
assert.ok(box().contains(document.activeElement), "the focus moves into the window");
key("Tab", { shiftKey: true });
const stops = [...box().querySelectorAll("a[href], button")];
assert.equal(document.activeElement, stops.at(-1));
key("Tab");
assert.equal(document.activeElement, stops[0], "and stays in it");
key("Escape");
assert.equal(dialogs().length, 0);
assert.equal(document.activeElement, opener, "and comes back");
assert.equal((await visit("/", {}, { keep: true })).length, 0, "closed with Esc");
[win] = await visit("/", KNOWN);
win.querySelector(".news__all").click();
assert.equal(dialogs().length, 0);
assert.equal((await visit("/", {}, { keep: true })).length, 0, "left by the link");
opener.remove();

// ------------------------------------------------------------------ which versions
[win] = await visit("/", { ...KNOWN, [SEEN]: "1.1.0" });
assert.ok(!win.querySelector(".news__earlier"), "only 1.1.1 was missed");
assert.equal((await visit("/", { ...KNOWN, [SEEN]: "1.1.0" }, { version: "1.1.0" })).length, 0);
assert.equal((await visit("/", { ...KNOWN, [SEEN]: "1.1.1" }, { version: "1.1.0" })).length, 0, "back to an older server: nothing");
assert.equal(realStorage.getItem(SEEN), "1.1.1");
assert.equal((await visit("/", { ...KNOWN, [SEEN]: WHATS_NEW[0].version }, { version: "1.1.2" })).length, 0, "a version without an entry");
assert.equal(realStorage.getItem(SEEN), "1.1.2");
assert.equal((await visit("/", KNOWN, { version: "" })).length, 0, "the page does not know its version");
assert.equal((await visit("/", { ...KNOWN, [SEEN]: "nonsense" })).length, 1);
const made = ["2.4", "2.3", "2.2", "2.1", "2.0"].map((version) => ({ version, summary: { de: `kurz ${version}`, en: `kurz ${version}` }, points: [{ kind: "new", window: true, de: "x", en: "x" }] }));
assert.deepEqual(D.missedVersions("2.0", "2.3", made).map((r) => r.version), ["2.3", "2.2", "2.1"]);
const long = D.openWhatsNew(made);
assert.ok(text(long).includes("kurz 2.3") && text(long).includes("kurz 2.2") && !text(long).includes("kurz 2.1"));
assert.ok(text(long).includes(de ? "Davor noch 2 weitere Updates." : "And 2 more updates before that."), text(long));
button(long).click();

// ------------------------------------------------------------------ blocked storage: never
const blocked = (over) => { globalThis.localStorage = new Proxy(realStorage, { get: (o, k) => (k in over ? over[k] : typeof o[k] === "function" ? o[k].bind(o) : o[k]) }); };
const fail = () => { throw new Error("SecurityError"); };
for (const over of [{ getItem: fail }, { setItem: fail }, { setItem: () => {} }]) {
  blocked(over);
  assert.equal((await visit("/", KNOWN)).length, 0, Object.keys(over)[0]);
  assert.equal((await go("/leaderboard")).length, 0);
}
globalThis.localStorage = realStorage;

// ------------------------------------------------------------------ pages where it waits for the next one
const QUIET = ["/account", "/admin", "/reset-password", "/verify-email", "/impressum", "/datenschutz", "/terms", "/licenses", "/dashboard", "/analysis"];
for (const path of QUIET) {      // the last two: signed out, they show the sign-in form
  assert.equal((await visit(path, KNOWN)).length, 0, path);
  assert.equal(realStorage.getItem(SEEN), null, path);
  assert.equal((await go("/circuits")).length, 1, `after ${path}`);
}
for (const [name, value] of [["pywebview", {}], ["chrome", { webview: {} }]]) {      // the PC app's analysis window
  window[name] = value;
  assert.equal((await visit("/circuits", KNOWN)).length, 0, name);
  delete window[name];
}
assert.equal((await visit("/whats-new", KNOWN)).length, 0, "the page itself says it all");
assert.equal((await go("/")).length, 0);

// ------------------------------------------------------------------ after the language, after the terms
const bar = showLanguageHint();
assert.equal((await visit("/", { garage16_theme: "light" })).length, 0, "not while the language is asked");
bar.remove();
assert.equal((await go("/")).length, 1);
const other = document.body.appendChild(document.createElement("div"));
other.setAttribute("aria-modal", "true");
assert.equal((await visit("/", KNOWN)).length, 0, "not over another window");
other.remove();

const signIn = (id) => store.setSession({ driverId: id, displayName: "Mika", viaCookie: true });
const terms = () => document.querySelector("[data-terms-dialog]");
let release;
answer = new Promise((r) => { release = r; });
signIn(1);
let asked = checkTerms();
assert.equal((await visit("/dashboard", KNOWN)).length, 0, "not before the server said whether the terms are accepted");
whoami = { terms_required: true };
release();
await asked;
await settle();
assert.ok(terms() && !dialogs().length, "the terms first");
await go("/leaderboard");
assert.equal(dialogs().length, 0);
document.getElementById("termsAge").checked = document.getElementById("termsAccept").checked = true;
button(terms()).click();
await settle();
assert.ok(!terms() && dialogs().length === 1, "then the window");
answer = null;
whoami = { terms_required: false };
signIn(2);
await visit("/dashboard", KNOWN);
await checkTerms();
await settle();
assert.equal(dialogs().length, 1, "terms accepted before: right away");
whoami = null;
signIn(3);
await visit("/dashboard", KNOWN);
await checkTerms();
await settle();
assert.equal(dialogs().length, 0, "nothing known about the terms: next time");
store.signOut();

// ------------------------------------------------------------------ the page
const app = document.getElementById("app");
const { renderWhatsNew } = await import("../../web/js/pages/whats_new.js");
const show = async (hash) => {
  window.history.replaceState(null, "", `/whats-new${hash}`);
  app.innerHTML = "";
  scrolled.length = 0;
  await renderWhatsNew(app);
  return [...app.querySelectorAll("details[open]")].map((n) => n.id);
};
assert.deepEqual(await show(""), [WHATS_NEW[0].version], "the newest is open");
assert.deepEqual(await show("#1.0.6"), [WHATS_NEW[0].version, "1.0.6"]);
assert.deepEqual(scrolled, ["1.0.6"]);
assert.deepEqual(await show("#app"), [WHATS_NEW[0].version]);
assert.deepEqual([...app.querySelectorAll("details")].map((n) => n.id), ALL.map((r) => r.version));
assert.equal(app.querySelector("h1").textContent, de ? "Was ist neu" : "What's new");
assert.equal(app.querySelector("time").textContent, de ? "26. Dezember 2026" : "26 December 2026");
for (const r of ALL) {
  const node = document.getElementById(r.version);
  assert.equal(node.querySelectorAll("li").length, r.points.length, r.version);
  assert.equal(!!node.querySelector("time"), !!r.date, r.version);
}
assert.deepEqual([...new Set([...app.querySelectorAll(".update__kind")].map(text))].sort(), de ? ["Behoben", "Neu", "Verbessert"] : ["Better", "Fixed", "New"]);

// ------------------------------------------------------------------ the data
for (let i = 1; i < ALL.length; i += 1) assert.ok(G.compareVersions(ALL[i - 1].version, ALL[i].version) > 0, ALL[i].version);
for (const r of ALL) {
  assert.ok(r.points.length && r.title.de && r.title.en, r.version);
  assert.ok(!r.date || /^2026-\d\d-\d\d$/.test(r.date), r.version);
  for (const p of r.points) assert.ok(["new", "better", "fixed"].includes(p.kind) && p.de && p.en && p.de !== p.en, `${r.version}: ${p.en}`);
}
for (const r of WHATS_NEW) {
  const shown = r.points.filter((p) => p.window).length;
  assert.ok(shown >= 1 && shown <= 5 && r.summary.de && r.summary.en, r.version);
}

// ------------------------------------------------------------------ the real website: page, window, link
realStorage.clear();
realStorage.setItem("garage16_language", lang);
meta.setAttribute("content", "1.1.1");
window.history.replaceState(null, "", "/impressum");
const { startRouter, navigate } = await import("../../web/js/core/router.js");
startRouter();
await settle(300);
assert.equal(dialogs().length, 0, "not on the legal notice");
await navigate("/setup");
await settle(100);
assert.equal(dialogs().length, 1);
dialogs()[0].querySelector(".news__version").click();
await settle(300);
assert.equal(dialogs().length, 0);
assert.equal(window.location.pathname + window.location.hash, "/whats-new#1.1.0");
assert.ok(document.getElementById("1.1.0").open);
assert.ok(document.querySelector('#siteFooter a[href="/whats-new"]'));
assert.ok(ROUTES.some((r) => r.name === "whats-new"));

console.log("V111_WHATS_NEW-OK", lang);
process.exit(0);
