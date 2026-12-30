// V0.9.1 — the REAL router and pages rendered in a chosen language (jsdom, canned backend).
//   node i18n_pages.test.mjs de     German stored  -> menu, status, pages are German
//   node i18n_pages.test.mjs en     English stored -> everything English, as before
//   node i18n_pages.test.mjs none   nothing stored -> English underneath AND the language popup on top
// (One language per process: the pages read it when they load, and changing it reloads the page.)
// Besides the right words it checks the failures that only show when a page really renders:
// a leftover "{0}", "undefined", a thrown error, an English text in the German pages.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import fs from "node:fs";

const mode = process.argv[2];
assert.ok(["de", "en", "none"].includes(mode), "usage: node i18n_pages.test.mjs de|en|none");

const html = fs.readFileSync(new URL("../../web/index.html", import.meta.url), "utf8").replace(/<script[^>]*><\/script>/g, "");
const dom = new JSDOM(html, { url: "http://localhost/#/", pretendToBeVisual: true });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, localStorage: dom.window.localStorage, sessionStorage: dom.window.sessionStorage });
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
dom.window.GARAGE16_API_BASE_URL = "";
if (mode !== "none") localStorage.setItem("garage16_language", mode);
localStorage.setItem("garage16_seen_version", "9999");   // V1.1.1: no "New in Garage16" window here
localStorage.setItem("lmu_garage_session", JSON.stringify({ driverId: 1, displayName: "Mika", viaCookie: true }));

const escaped = [];
process.on("unhandledRejection", (e) => escaped.push(e));
dom.window.addEventListener("error", (e) => escaped.push(e.error || e.message));

const unexpected = [];
globalThis.fetch = async (url) => {
  const p = new URL(url, "http://x").pathname;
  const json = (body, status = 200) => ({ ok: status < 400, status, statusText: String(status), json: async () => body, text: async () => JSON.stringify(body) });
  if (p === "/api/v1/public/leaderboards/default") return json({ track_name: null, car_class: null, drivers: 0, laps: 0, source: null });   // V1.0.5 WP-E
  if (p === "/api/v1/public/activity") return json([{ driver_name: "Nito", track_name: "Le Mans", car_name: "#7", lap_time: 211.5, created_at: "2026-10-01T10:00:00" }]);
  if (p === "/api/v1/teams/mine") return json([{ id: 5, name: "Red", member_count: 3, role: "admin", invite_code: "ABCD" }]);
  if (p === "/api/v1/invitations/mine") return json([]);
  if (p === "/api/v1/accounts/me") return json({ driver_id: 1, display_name: "Mika", email: "m@x.de", email_verified: false, discord_linked: false, has_password: true });
  if (p === "/api/v1/accounts/sessions") return json([]);
  if (p === "/api/v1/accounts/devices") return json([]);
  if (p === "/api/v1/accounts/me/storage") return json({ used_bytes: 17e9, limit_bytes: 20 * 1024 ** 3, laps: 2, groups: [{ group: "best", laps: 1, bytes: 9e9 }, { group: "invalid", laps: 1, bytes: 8e9 }], tracks: [{ track_name: "Le Mans", car_model: "499P", laps: 2, bytes: 17e9 }] });
  if (p === "/api/v1/accounts/llm") return json({ allowed: false, mode: "selected", message: "not enabled", keys: [], max_keys: 5, tools: [] });   // V1.0.4
  if (p === "/api/v1/public/stats") return json({ laps: 12, drivers: 3, tracks: 2, track_records: [{ lap_id: 9, track_name: "Le Mans", car_class: "Hypercar", car_model: "Ferrari 499P", lap_time: 211.5, driver_id: 1, driver_name: "Nito" }], server_version: "1.0.4", links: { releases: "https://github.com/o/r/releases/latest", discord: null } });   // V1.0.4: start page figures + footer
  if (p === "/api/v1/accounts/discord") return json({ linked: false });
  if (p === "/api/v1/public/drivers/1/progress") return json({ combos: [], selected: null, days: [] });
  if (p.startsWith("/api/v1/public/drivers/by-slug/")) return json({ driver_id: 1, display_name: "Mika", slug: "mika", renamed: false });
  if (p === "/api/v1/public/drivers/1") return json({ driver_id: 1, display_name: "Mika", total_laps: 4, tracks_driven: 2, cars_driven: 1, personal_records: [], teams: [{ team_id: 5, team_name: "Red", role: "owner" }], recent_activity: [
    { record_type: "WR", track_name: "Spa", car_name: "#7", lap_time: 139.0, created_at: "2026-10-01T10:00:00" },
    { record_type: "TEAM_BEST", track_name: "Spa", car_name: "#7", lap_time: 139.0, created_at: "2026-10-01T10:00:00" },
    { record_type: "PR", track_name: "Spa", car_name: "#7", lap_time: 139.0, created_at: "2026-10-01T10:00:00" }] });
  if (p === "/api/v1/laps") return json([]);
  if (p === "/api/v1/laps/facets") return json({ facets: [] });
  if (p === "/api/v1/dashboard/sessions") return json({ total: 0, offset: 0, sessions: [], report: null, share: { teams: [], shared: [] } });   // V1.0.5
  if (p === "/api/v1/drivers/me/lap-counts") return json({ rows: [{ car_class: "Hypercar", track_name: "Le Mans", car_model: "Ferrari 499P", valid: 3, invalid: 1, in_review: 0, not_scored: 0 }] });   // V1.1
  if (p === "/api/v1/goals") return json({ goals: [] });   // V1.0.5 (C2) the dashboard's goals card
  if (p === "/api/v1/teams/5/records") return json([]);
  if (p === "/api/v1/public/catalog/venues") return json([{ venue: "Le Mans", lap_count: 3, layouts: [] }]);
  if (p === "/api/v1/public/catalog/class-options") return json([{ name: "Hypercar", lap_count: 3 }]);  // V0.9.6: a track is preselected
  if (p === "/api/v1/public/circuits") return json({ venues: [{ venue: "Le Mans", lap_count: 0, layouts: [] }] });
  if (p === "/api/v1/public/analysis/channels") return json({ channels: [], default: [] });
  if (p === "/api/v1/health") return json({ status: "ok", version: "0.9.2", client_download_url: "https://dl.example/Garage16-Client-Setup.exe" });
  if (p === "/api/v1/public/legal") return json({ operator: { name: "Erika Mustermann", address: ["Musterstraße 1", "12345 Musterstadt"], email: "erika@example.com" }, min_age: 16, terms_version: "2026-10-24", registration: "open" });
  if (p === "/api/v1/auth/providers") return json({ providers: [], client_browser_sign_in: false });   // V1.1: nothing set up
  if (p === "/api/v1/auth/identities") return json({ has_password: true, proven: false, linked: [], can_link: [] });
  unexpected.push(p);
  return json({ detail: "not mocked" }, 404);
};

await import("../../web/js/main.js");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
await sleep(80);
const text = (node) => node.textContent.replace(/\s+/g, " ").trim();
const app = () => document.getElementById("app");
const page = async (hash) => { window.location.hash = hash; await sleep(140); return text(app()); };

// words for the two languages, in the order of the pages below
const WORDS = {
  en: {
    // V0.9.2: "Download" added to the menu (the two client editions, pages/download.js)
    // V0.9.4: two dashboards — "LapTime Analyzer" (#/analysis) and "Stint Analyzer" (#/stints)
    // V1.0: "Setup guide" and "Legal" at the foot of the menu
    nav: ["Dashboard", "Teams", "LapTime Analyzer", "Stint Analyzer", "Training history", "Leaderboard", "Circuits", "Drivers", "Account", "Download", "Setup guide", "Legal"], status: "signed in as Mika",
    pages: {
      "#/": ["Your LMU Data. Your Records. Your Team.", "Recent Activity", "Explore Leaderboards", "What Garage16 Does"],
      "#/teams": ["Your teams", "3 member(s) — admin", "invite: ABCD", "Create a team", "Join a team"],
      "#/dashboard": ["Welcome back, Mika.", "0 / 0 team bests held", "Recent Activity", "Garage16 Best", "Personal best", "Driven laps: 4 laps"],
      "#/driver/1": ["Garage16 Driver", "Driven laps", "Personal Records", "owner", "Tracks", "Garage16 Best", "Team Best", "Personal best"],
      "#/account": ["Account", "Display name", "Desktop Client Credentials"],
      "#/leaderboard": ["Leaderboard", "By class", "Le Mans · 3 laps"],
      "#/circuits": ["Circuits", "Find a track", "No laps yet — be the first!"],
      "#/analysis": ["LapTime Analyzer", "Quick start", "You vs. Garage16 Best", "You vs. Team Best", "You vs. My Best", "Choose Lap 1"],
      "#/download": ["Download Garage16", "Client + analysis app", "Download Client", "The analysis in its own window — no browser needed", "Not available yet"],
      "#/setup": ["Set up Garage16", "Done — you are signed in.", "Connect the client to your account", "If something does not work"],
      "#/discord": ["Garage16 in your Discord", "Add the bot to Discord", "Optional: announce every Garage16 Best", "If something does not work"],   // V1.0.6 WP-5
      "#/legal": ["Legal notice", "Information pursuant to § 5", "Erika Mustermann", "Musterstraße 1"],
      "#/legal?tab=privacy": ["Who is responsible?", "garage16_session", "Cloudflare, Inc."],
      "#/legal?tab=terms": ["Fair play", "at least 16 years old"],
      "#/nowhere": ["Page not found"],
    },
  },
  de: {
    nav: ["Dashboard", "Teams", "Rundenanalyse", "Stint-Analyse", "Trainings-Verlauf", "Leaderboard", "Strecken", "Fahrer", "Konto", "Download", "Einrichtung", "Rechtliches"], status: "angemeldet als Mika",
    pages: {
      "#/": ["Deine LMU-Daten. Deine Rekorde. Dein Team.", "Letzte Aktivität", "Leaderboards ansehen", "Was Garage16 kann"],
      "#/teams": ["Deine Teams", "3 Mitglied(er) — Admin", "Einladung: ABCD", "Team erstellen", "Einem Team beitreten"],
      "#/dashboard": ["Willkommen zurück, Mika.", "0 / 0 Team-Bestzeiten gehalten", "Letzte Aktivität", "Garage16 Best", "Persönliche Bestzeit", "Gefahrene Runden: 4 Runden"],
      "#/driver/1": ["Garage16-Fahrer", "Gefahrene Runden", "Persönliche Rekorde", "Besitzer", "Strecken", "Garage16 Best", "Team Best", "Persönliche Bestzeit"],
      "#/account": ["Konto", "Anzeigename", "Zugangsdaten des Desktop-Clients"],
      "#/leaderboard": ["Leaderboard", "Nach Klasse", "Le Mans · 3 Runden"],
      "#/circuits": ["Strecken", "Strecke finden", "Noch keine Runden — sei der Erste!"],
      "#/analysis": ["Rundenanalyse", "Schnellstart", "Du vs. Garage16 Best", "Du vs. Team Best", "Du vs. Meine Beste", "Runde 1 wählen"],
      "#/download": ["Garage16 herunterladen", "Client + Analysetool", "Client herunterladen", "Die Analyse im eigenen Fenster — ganz ohne Browser", "Noch nicht verfügbar"],
      "#/setup": ["Garage16 einrichten", "Erledigt — du bist angemeldet.", "Client mit deinem Konto verbinden", "Wenn etwas nicht klappt"],
      "#/discord": ["Garage16 in deinem Discord", "Bot zu Discord hinzufügen", "Optional: jedes Garage16 Best melden", "Wenn etwas nicht klappt"],   // V1.0.6 WP-5
      "#/legal": ["Impressum", "Angaben gemäß § 5", "Erika Mustermann", "Musterstraße 1"],
      "#/legal?tab=privacy": ["Wer ist verantwortlich?", "garage16_session", "Cloudflare, Inc."],
      "#/legal?tab=terms": ["Fair Play", "mindestens 16 Jahre alt"],
      "#/nowhere": ["Seite nicht gefunden"],
    },
  },
};
// English phrases that must be gone from the German pages (a few that are easy to leave behind)
const ENGLISH_LEFTOVERS = ["Recent Activity", "Create a team", "Join a team", "Welcome back", "Personal Records", "Quick start", "Choose Lap", "Loading", "No activity yet", "Page not found", "member(s) —", "Display name", "Find a track", "Sign in", "Save", "Cancel"];

const lang = mode === "de" ? "de" : "en";
const words = WORDS[lang];

// ---------------------------------------------------------------- the shell
const nav = [...document.querySelectorAll("#navLinks a")].map((a) => a.textContent);
assert.deepEqual(nav, words.nav, "menu labels");
assert.equal(document.getElementById("statusText").textContent, words.status);
assert.equal(document.documentElement.lang, lang);
assert.equal(document.querySelector(".mobile-bar__toggle").getAttribute("aria-label"), lang === "de" ? "Menü umschalten" : "Toggle menu");
const buttons = [...document.querySelectorAll(".lang-switch:not(.theme-switch) button")];
assert.deepEqual(buttons.map((b) => b.textContent), ["EN", "DE"], "the EN | DE switch is in the menu");
assert.deepEqual(buttons.map((b) => b.getAttribute("aria-pressed")), lang === "de" ? ["false", "true"] : ["true", "false"]);

// ---------------------------------------------------------------- the language hint (V1.0.4)
const hint = document.querySelector("[data-language-hint]");
assert.equal(document.querySelector("[data-language-popup]"), null, "no dialog in front of the page");
if (mode === "none") {
  assert.ok(hint, "first visit: a small bar offers the languages");
  assert.deepEqual([...hint.querySelectorAll("button[data-lang]")].map((b) => b.textContent), ["English", "Deutsch"]);
  assert.ok(text(app()).includes("Your LMU Data"), "...while the page underneath is English (an English browser)");
} else {
  assert.equal(hint, null, "a stored language: no bar");
}

// ---------------------------------------------------------------- every page
for (const [hash, expected] of Object.entries(words.pages)) {
  const body = await page(hash);
  for (const phrase of expected) assert.ok(body.includes(phrase), `${hash} should contain "${phrase}" — got: ${body.slice(0, 300)}`);
  for (const bad of ["{0}", "{1}", "undefined", "[object", "NaN", "null"]) assert.ok(!body.includes(bad), `${hash} shows "${bad}": ${body.slice(0, 300)}`);
  // the server's record codes are never shown raw, and nothing is called a world record (spec §51)
  for (const code of ["TEAM_BEST", " WR ", "world record", "Weltrekord"]) assert.ok(!(" " + body + " ").includes(code), `${hash} shows "${code}"`);
  assert.equal(app().querySelector(".notice--error"), null, `${hash} shows an error: ${text(app())}`);
  if (lang === "de") {
    for (const english of ENGLISH_LEFTOVERS) assert.ok(!body.includes(english), `${hash} still has English "${english}": ${body.slice(0, 300)}`);
  }
}
if (mode === "none") {
  // choosing a language (done last: it switches this process to German)
  let reloaded = 0;
  const { hooks } = await import("../../web/js/core/i18n.js");
  hooks.reload = () => { reloaded += 1; };
  document.querySelector('[data-language-hint] [data-lang="de"]').click();
  assert.equal(localStorage.getItem("garage16_language"), "de");
  assert.equal(reloaded, 1, "the page reloads after the choice");
  assert.equal(document.querySelector("[data-language-hint]"), null);
}
assert.deepEqual(unexpected, [], "every request the pages made was one the test knows about");
assert.deepEqual(escaped, [], "no JavaScript error escaped anywhere");
console.log(`I18N-PAGES-${mode.toUpperCase()}-OK`);
process.exit(0);
