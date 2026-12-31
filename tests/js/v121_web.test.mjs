// V1.2.1: a page that is still loading never draws into the next one; errors in the visitor's words; the storage section; the admin's
// notes about the newest client and the reference times.
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const lang = process.argv[2] === "en" ? "en" : "de";
const dom = new JSDOM(`<!doctype html><html><body><div id="langSwitchSlot"></div><div id="pitwall"></div><main class="panel" id="app" role="main"></main></body></html>`, { url: "http://localhost/", pretendToBeVisual: true });
for (const key of ["window", "document", "localStorage", "sessionStorage", "HTMLElement", "Node", "Event", "CustomEvent"]) globalThis[key] = key === "window" ? dom.window : dom.window[key];
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.location = dom.window.location;
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.scrollTo = () => {};
localStorage.setItem("garage16_language", lang);
localStorage.setItem("garage16_seen_version", "9999");
console.warn = () => {};
const settle = (ms = 25) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------ a server that answers when the test says so
const held = [];
let answers = {};
const sent = [];
const json = (body, status = 200, headers = {}) => ({ ok: status < 400, status, statusText: "Bad Gateway", headers: { get: (k) => headers[k] ?? null },
  json: async () => { if (body === undefined) throw new Error("no JSON"); return body; } });
globalThis.fetch = async (url, init = {}) => {
  const path = new URL(url, "http://localhost").pathname.replace("/api/v1/", "");
  sent.push([`${init.method || "GET"} ${path}`, init.body ? JSON.parse(init.body) : null]);
  const answer = answers[`${init.method || "GET"} ${path}`];
  if (answer === "hold") return new Promise((resolve) => held.push(resolve));
  if (answer === "offline") throw new TypeError("Failed to fetch");
  return answer ? (typeof answer === "function" ? answer() : answer) : json({ detail: `unexpected ${path}` }, 404);
};
const { store } = await import("../../web/js/core/state.js");
const router = await import("../../web/js/core/router.js");
const { initLanguage, setLanguage } = await import("../../web/js/core/i18n.js");
setLanguage(lang);
await initLanguage();
await settle(50);
const app = () => document.getElementById("app");
const text = (node = app()) => node.textContent.replace(/\s+/g, " ").trim();
const go = (path) => router.navigate(path);

// ------------------------------------------------------------------ pages do not mix
const profile = { driver_id: 1, display_name: "Alex", total_laps: 1, official_laps: 1, personal_records: [], recent_activity: [], teams: [], tracks: [] };
answers = { "GET public/legal": json({}), "GET public/stats": json({}), "GET drivers/lookup": json({ driver_id: 1, display_name: "Alex", slug: "alex" }), "GET public/catalog/venues": json([]) };
router.startRouter();
await settle(80);
for (const [slow, hold] of [["/driver/1", "GET public/drivers/1"], ["/download", "GET public/client"], ["/circuits", "GET circuits"]]) {
  answers[hold] = "hold";
  for (const key of Object.keys(answers)) if (key.startsWith("GET circuits")) answers[key] = "hold";
  const first = go(slow);
  await settle(300);                        // its page is on, its data is not
  const before = app();
  await go("/gibt-es-nicht");
  const alone = text(), title = document.title, address = window.location.pathname;
  assert.notEqual(app(), before, `${slow}: the next page has an element of its own`);
  assert.equal(document.querySelectorAll("#app").length, 1);
  held.splice(0).forEach((resolve) => resolve(json(profile)));
  await Promise.race([first, settle(200)]);
  await settle(50);
  assert.equal(text(), alone, `${slow} drew into the next page`);
  assert.deepEqual([document.title, window.location.pathname], [title, address], `${slow} changed title or address of the next page`);
}
// whoever comes late says where he comes from: nothing happens once his page is gone
const gone = document.createElement("div");
const [title, address] = [document.title, window.location.href];
router.setTitle("late", gone);
router.setAddress("/late", gone);
await router.navigate("/late", { from: gone });
assert.deepEqual([document.title, window.location.href], [title, address]);
router.setTitle("mine", app());
router.setAddress("/mine", app());
assert.deepEqual([document.title, window.location.pathname], ["mine – Garage16", "/mine"]);

// ------------------------------------------------------------------ what went wrong, in the visitor's words
const { apiRequest } = await import("../../web/js/core/api.js");
const de = lang === "de";
const failure = async (answer) => { answers["GET x"] = answer; try { await apiRequest("/api/v1/x"); } catch (err) { return err; } assert.fail("no error"); };
const says = async (answer, english, german) => {
  const err = await failure(answer);
  assert.ok(err.message.startsWith(de ? german : english), err.message);
  for (const bad of ["CORS", "Failed to fetch", "Bad Gateway", "Internal", "http://", "undefined", "[object"]) assert.ok(!err.message.includes(bad), err.message);
  return err;
};
assert.equal((await says("offline", "The server cannot be reached.", "Der Server ist nicht erreichbar.")).status, 0);
for (const status of [502, 503, 504, 520, 530]) await says(json(undefined, status), "The server is not available", "Der Server ist gerade nicht verfügbar");
assert.match((await says(json({ detail: "Internal server error", request_id: "abc123" }, 500), "Something went wrong on the server", "Auf dem Server ist etwas schiefgelaufen")).message, /abc123$/);
assert.match((await says(json(undefined, 500, { "X-Request-ID": "h77" }), "Something went wrong on the server", "Auf dem Server ist etwas schiefgelaufen")).message, /h77$/);
await says(json({ detail: "Rate limit exceeded" }, 429), "Too many requests", "Zu viele Anfragen");
assert.equal((await says(json({ detail: { code: "BUSY", message: "x" } }, 503), "The server is busy", "Der Server ist gerade ausgelastet")).code, "BUSY");
await says(json({ detail: { code: "MAINTENANCE", message: "x" } }, 503), "A backup is running", "Auf dem Server läuft gerade ein Backup");
await says(json(undefined, 418), "The request failed (error 418)", "Die Anfrage ist fehlgeschlagen (Fehler 418)");
assert.equal((await failure(json({ detail: "This name is taken." }, 409))).message, "This name is taken.", "the server's own reason stays");
const { loadError } = await import("../../web/js/core/load_error.js");
const shown = loadError(new Error("why"));
assert.ok(shown.textContent.startsWith("why") && shown.querySelector("button").textContent === (de ? "Erneut versuchen" : "Try again"));

// ------------------------------------------------------------------ storage
store.setSession({ driverId: 1, displayName: "Alex", viaCookie: true });
const { createStorageCard, size } = await import("../../web/js/pages/account_storage.js");
assert.deepEqual([0, 512 * 1024, 5.25 * 1024 ** 2, 300 * 1024 ** 2, 3.5 * 1024 ** 3].map(size), de ? ["0 MB", "0,5 MB", "5,3 MB", "300 MB", "3,5 GB"] : ["0 MB", "0.5 MB", "5.3 MB", "300 MB", "3.5 GB"]);
const GB = 1024 ** 3;
const usage = (used) => json({ used_bytes: used * GB, limit_bytes: 20 * GB, laps: 7, tracks: [{ track_name: "Le Mans", car_model: "499P", laps: 5, bytes: 9 * GB }, { track_name: "Monza", car_model: "963", laps: 2, bytes: GB }],
  groups: [["best", 2], ["reference", 0], ["counting", 1], ["not_scored", 1], ["review", 1], ["invalid", 2]].map(([group, laps]) => ({ group, laps, bytes: laps * GB })) });
const open = async (used) => {
  answers["GET accounts/me/storage"] = usage(used);
  const card = createStorageCard();
  document.body.appendChild(card.card);
  await card.load();
  return card;
};
let { card } = await open(10);
const q = (sel) => card.querySelector(sel);
assert.ok(text(card).includes(de ? "10,0 GB von 20,0 GB belegt (50 %)" : "10.0 GB of 20.0 GB used (50 %)"), text(card));
assert.equal(q(".storage-bar span").style.width, "50%");
assert.equal(q(".notice"), null, "no warning at half");
assert.equal(card.querySelectorAll("table")[0].querySelectorAll("tbody tr").length, 5, "a kind without laps is left out");
({ card } = await open(16));
assert.ok(q(".notice--basic") && !q(".notice--error"), "a warning from 80 %");
({ card } = await open(20.5));
assert.ok(q(".notice--error"), "full");
assert.equal(q(".storage-bar span").style.width, "100%");

const submit = async () => { q("form").dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true })); await settle(); };
const box = (value) => q(`input[value="${value}"]`);
assert.deepEqual(["invalid", "not_scored", "counting"].map((g) => box(g).checked), [true, false, false], "only what counts nowhere is chosen at first");
assert.equal(box("best") || box("reference") || box("review"), null, "what always stays cannot be chosen");
box("invalid").checked = false;
sent.length = 0;
await submit();
assert.equal(sent.length, 0, "nothing chosen: nothing asked");
box("invalid").checked = box("counting").checked = true;
q("#storageWhere").value = "2";
q("#storageAge").value = "90";
answers["POST accounts/me/storage/preview"] = json({ laps: 3, bytes: 2 * GB, first: 1.7e9, last: 1.71e9, up_to_id: 44, selection: "abc" });
await submit();
const choice = { groups: ["invalid", "counting"], older_than_days: 90, track_name: "Monza", car_model: "963" };
assert.deepEqual(sent.at(-1), ["POST accounts/me/storage/preview", choice]);
const danger = () => q(".btn--danger");
assert.equal(danger().textContent, de ? "3 Runden endgültig löschen" : "Delete 3 laps for good");
q("#storageAge").dispatchEvent(new dom.window.Event("change", { bubbles: true }));
assert.equal(danger(), null, "another choice: the old answer and its button are gone");
await submit();
let asked = "";
globalThis.window.confirm = (question) => { asked = question; return false; };
sent.length = 0;
danger().click();
await settle();
assert.ok(asked.includes("3") && sent.length === 0, "no without a yes");
globalThis.window.confirm = () => true;
answers["POST accounts/me/storage/delete"] = json({ laps: 3, bytes: 2 * GB });
answers["GET accounts/me/storage"] = usage(8);
danger().click();
danger().click();                              // twice, quickly
await settle();
assert.deepEqual(sent.filter(([p]) => p.endsWith("delete")), [["POST accounts/me/storage/delete", { ...choice, laps: 3, up_to_id: 44, selection: "abc" }]], "exactly what was shown, once");
assert.ok(q(".notice--success") && text(card).includes(de ? "8,0 GB von" : "8.0 GB of"), "and the figures are new");
assert.equal(q("#storageWhere").value, "2", "the choice stays");
await submit();
answers["POST accounts/me/storage/delete"] = json({ detail: { code: "LAPS_CHANGED", message: "x" } }, 409);
danger().click();
await settle();
assert.ok(q(".notice--error") && !danger(), "changed meanwhile: said, and the button is gone");
answers["POST accounts/me/storage/preview"] = json({ laps: 0, bytes: 0, first: null, last: null, up_to_id: null });
await submit();
assert.ok(q(".notice--basic") && !danger());

// ------------------------------------------------------------------ admin: newest client, reference times
const { lockoutSummary } = await import("../../web/js/pages/admin_versions.js");
const base = { min_client_version: "1.0.2", latest_client_version: "1.1.1.1", locked_out_by_current_minimum: 0, locked_out_by_latest_as_minimum: 0, drivers_unknown: 0, drivers_total: 1 };
const summary = (extra) => lockoutSummary({ ...base, ...extra });
assert.ok(summary({ latest_client_source: "github", latest_client_problem: null }).textContent.includes("GitHub"));
assert.ok(summary({ latest_client_source: "setting", latest_client_problem: "old" }).querySelector(".notice--error").textContent.includes("GARAGE16_LATEST_CLIENT_VERSION"));
assert.ok(summary({ latest_client_source: "setting", latest_client_problem: "unreadable" }).querySelector(".notice--error"));
assert.equal(summary({}).querySelector(".notice--error"), null, "an older server says nothing about it");
const { renderOperationsTab } = await import("../../web/js/pages/admin.js");
const operations = async (references) => {
  answers["GET admin/operations"] = json({ server_version: "1", analysis_cache_version: 1, insights_version: 9, references, uploads: { total: 0, counts: { accepted: 0, duplicate: 0, rejected: 0, error: 0 },
    failure_rate: null, client_versions: [], reasons: [], recent_failures: [], timeline: [], duration_ms: { p50: null, p95: null, max: null } } });
  const tab = await renderOperationsTab("tok");
  await settle(5);
  const row = [...tab.querySelectorAll(".card-row")].find((r) => r.textContent.startsWith(de ? "Referenzzeiten" : "Reference times"));
  return row ? { text: text(row) + (row.nextElementSibling ? text(row.nextElementSibling) : ""), tone: row.lastChild.className } : null;
};
assert.equal(await operations(undefined), null);
assert.match((await operations({ enabled: false })).text, de ? /aus/ : /off/);
assert.match((await operations({ enabled: true })).text, de ? /noch nicht abgerufen/ : /not fetched yet/);
let state = await operations({ enabled: true, ok: true, checked_at: "2026-12-30T03:00:00", good_at: "2026-12-30T03:00:00", rows: 120, skipped: 2, unassigned: 1 });
assert.ok(state.text.includes("120") && state.text.includes("2") && state.tone.includes("tag--valid"));
state = await operations({ enabled: true, ok: false, checked_at: "2026-12-30T03:00:00", good_at: "2026-12-28T03:00:00", rows: 120, error: "only 3 rows" });
assert.ok(state.text.includes("only 3 rows") && state.tone.includes("tag--invalid"));
console.log(`V121_WEB-OK ${lang}`);
process.exit(0);
