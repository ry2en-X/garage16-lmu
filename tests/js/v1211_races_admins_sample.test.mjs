// V1.2.1.1: team races, admins with their own account, the sample analysis for visitors — what the pages ask, show and send.
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";

const lang = process.argv[2] === "en" ? "en" : "de";
const de = lang === "de";
const dom = new JSDOM(`<!doctype html><html><body><div id="langSwitchSlot"></div><div id="pitwall"></div><main class="panel" id="app" role="main"></main></body></html>`, { url: "http://localhost/", pretendToBeVisual: true });
for (const key of ["window", "document", "localStorage", "sessionStorage", "HTMLElement", "SVGElement", "Node", "Event", "CustomEvent"]) globalThis[key] = key === "window" ? dom.window : dom.window[key];
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.location = dom.window.location;
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.requestAnimationFrame = dom.window.requestAnimationFrame.bind(dom.window);
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.scrollTo = () => {};
dom.window.confirm = () => true;
localStorage.setItem("garage16_language", lang);
localStorage.setItem("garage16_seen_version", "9999");
const settle = (ms = 30) => new Promise((r) => setTimeout(r, ms));

const calls = [];
let answers = {};
globalThis.fetch = async (url, init = {}) => {
  const at = new URL(url, "http://localhost");
  const path = at.pathname.replace("/api/v1/", "");
  const method = init.method || "GET";
  calls.push({ method, path, query: Object.fromEntries(at.searchParams), body: init.body ? JSON.parse(init.body) : undefined, headers: init.headers || {} });
  let found = answers[`${method} ${path}`] ?? (method === "GET" ? answers[path] : undefined);
  if (typeof found === "function") found = found(init.body ? JSON.parse(init.body) : undefined);
  const [status, body] = Array.isArray(found) && typeof found[0] === "number" && found.length === 2 ? found : found === undefined ? [404, { detail: `unexpected ${method} ${path}` }] : [200, found];
  return { ok: status < 400, status, statusText: String(status), headers: { get: () => null }, json: async () => body };
};
const last = (method, path) => calls.filter((c) => c.method === method && c.path === path).at(-1);
const { store } = await import("../../web/js/core/state.js");
const router = await import("../../web/js/core/router.js");
const { initLanguage, setLanguage } = await import("../../web/js/core/i18n.js");
setLanguage(lang);
await initLanguage();
const app = () => document.getElementById("app");
const text = () => app().textContent.replace(/\s+/g, " ");
const open = async (path) => { await Promise.race([router.navigate(path), settle(600)]); await settle(150); };

// ---------------------------------------------------------------- team races
const row = (id, driver, n, stint, more = {}) => ({ id, driver_id: driver, part: stint, lap_number: n, lap_time: 90 + (id % 5) / 10, is_valid: true, counts: true, recorded_at: 1_750_000_000 + n * 90,
  sector_times: [30, 30, 30], track_temp: 30, condition: "dry", pit: null, pitstops: null, place: null, compound: "Medium", fuel_start_l: 50, fuel_end_l: 48, fuel_used_l: 2, fuel_added_l: null,
  wear_left_avg: 90, wear_left_pct: null, wear_used_avg: 0.5, tyre_temp_avg: 80, tyre_pressure_avg: 180, flags: [], clean: true, stint, tyre_set: 1, tyre_age: n, traffic_ahead_share: null, ...more });
const laps = [1, 2, 3, 4, 5].map((n) => row(n, 1, n, 1)).concat([7, 8, 9, 10].map((n) => row(n, 2, n, 2)), [row(11, 2, 11, 2, { is_valid: false, counts: false, flags: ["invalid"], clean: false })]);
const stint = (number, reasons, ids) => ({ number, reasons, lap_ids: ids, first_lap: ids[0], last_lap: ids.at(-1), laps: ids.length, clean_laps: ids.length, compound: "Medium", tyre_set: 1, wear_left_start: 95, wear_left_end: 90, duration_s: 500 });
const race = (over = {}) => ({
  race: { id: 4, name: "24 h <b>Le Mans</b>", track_name: "Le Mans", car_model: "Ferrari 499P", session_type: 10, started: 1_750_000_000, team: { id: 9, name: "HyperMotion" }, owner: { id: 1, name: "Anna" }, own: true, may_delete: true },
  parts: [{ id: 1, driver: { id: 1, name: "Anna" }, own: true, status: "in", proven: true, laps: 5, left_out: { other_car: 3 }, may_remove: true, may_confirm: false },
    { id: 2, driver: { id: 2, name: "Bert" }, own: false, status: "in", proven: true, laps: 5, left_out: {}, may_remove: true, may_confirm: false },
    { id: 3, driver: { id: 3, name: "Cleo" }, own: false, status: "waiting", proven: false, laps: 0, left_out: {}, may_remove: true, may_confirm: true }],
  drivers: [{ driver_id: 1, name: "Anna", stints: 1, laps: 5, driven_s: 451, clean_laps: 5, best: 90, median: 90.2, fuel_per_lap_l: 2 }, { driver_id: 2, name: "Bert", stints: 1, laps: 5, driven_s: 452, clean_laps: 4, best: 90, median: 90.3, fuel_per_lap_l: 2.1 }],
  driver_changes: [{ after_lap_id: 5, next_lap_id: 7, from: 1, to: 2, unrecorded_s: 102.4 }],
  driver: { id: null, name: "24 h", own: false }, partial: false, track_name: "Le Mans", car_model: "Ferrari 499P", car_class: "Hypercar", session_type: 10, started: 1_750_000_090, ended: 1_750_000_990,
  laps, stints: [stint(1, ["session_start"], [1, 2, 3, 4, 5]), stint(2, ["driver"], [7, 8, 9, 10, 11])], pit_stops: [], tyre_sets: [{ number: 1, compound: "Medium", stints: [1, 2], laps: 10, wear_left_start: 95, wear_left_end: 90, new_at_start: null }],
  reference_lap_time: 90.2, summary: { laps: 10, has_pit_data: true, has_context: true, has_traffic: true }, rule_sets: [], ...over });
const base = { "public/legal": {}, "public/stats": { laps: 0 }, "public/catalog/venues": [], "public/sample": { a: null, b: null }, "public/reference-times": { times: [] } };
answers = { ...base, "team-races": { races: [], teams: [] } };
store.setSession({ driverId: 1, displayName: "Anna", viaCookie: true });
router.startRouter();
await settle(60);
await open("/team-races");
assert.match(text(), de ? /Noch keine Rennen/ : /No races yet/);

answers["team-races"] = { races: [{ ...race().race, drivers: ["Anna", "Bert"], waiting: 1 }], teams: [] };
answers["team-races/4"] = race();
await open("/team-races/");
assert.equal(app().querySelector("[data-race='4'] a").getAttribute("href"), "/team-races/4");
assert.match(text(), de ? /1 Session wartet/ : /1 session waits/);
await open("/team-races/4");
assert.equal(app().querySelector("h1").textContent, "24 h <b>Le Mans</b>", "a name is text, never markup");
assert.match(text(), de ? /nicht dabei: 3 Runden in einem anderen Auto/ : /left out: 3 laps in another car/);
assert.match(text(), de ? /Nach Runde 5: Anna → Bert, 102 s/ : /After lap 5: Anna → Bert, 102 s/);
const lapsTable = app().querySelector("#stint-laps");
assert.ok([...lapsTable.querySelectorAll("th")].some((th) => th.textContent === (de ? "Fahrer" : "Driver")) && /Bert/.test(lapsTable.textContent));
assert.ok(lapsTable.querySelector("a[href='/analysis/10']") && !lapsTable.querySelector("a[href='/analysis/11']"), "a team mate's invalid lap opens nowhere");
assert.match(app().querySelector("#stint-stints").textContent, de ? /Fahrerwechsel/ : /driver change/);
assert.ok(!app().querySelector("#stint-sessions") && !app().querySelector("#stint-drivers"));
// the file for a spreadsheet names the driver, and a name is never a formula there
const { lapsCsv } = await import("../../web/js/stints/section_compare.js");
const named = race({ drivers: [{ driver_id: 1, name: "=HYPERLINK(1)" }, { driver_id: 2, name: "Bert" }] });
const csv = lapsCsv(named, new Set()).split("\r\n");
assert.ok(csv[0].startsWith("driver;lap;") && csv[1].startsWith("'=HYPERLINK(1);1;") && csv[6].startsWith("Bert;7;"), csv.slice(0, 2).join("|"));
assert.ok(lapsCsv({ ...named, race: undefined }, new Set()).startsWith("lap;stint;"));
// only the owner has the button; a refusal is said in the visitor's language and changes nothing
const confirm = () => app().querySelectorAll("[data-confirm]");
assert.equal(confirm().length, 1);
answers["POST team-races/4/parts/3/confirm"] = [409, { detail: { code: "simultaneous", message: "Somebody else …" } }];
confirm()[0].click();
await settle(60);
assert.match(text(), de ? /Im Auto dieses Rennens ist im selben Moment jemand anderes gefahren/ : /Somebody else was driving the car of this race at the same moment/);
assert.equal(confirm()[0].disabled, false);
answers["POST team-races/4/parts/3/confirm"] = { status: "in" };
answers["team-races/4"] = race({ parts: race().parts.slice(0, 2) });
confirm()[0].click();
await settle(150);
assert.equal(app().querySelectorAll("#race-parts").length, 1, "drawn anew, not twice");
assert.equal(confirm().length, 0);
answers["team-races/4"] = race({ laps: [], stints: [], drivers: [], driver_changes: [] });
await open("/team-races");
await open("/team-races/4");
assert.match(text(), de ? /In diesem Rennen gibt es keine Runden mehr/ : /No laps in this race any more/);

// ---------------------------------------------------------------- from a session of one's own
const session = { ...race(), race: undefined, parts: undefined, drivers: undefined, driver: { id: 1, name: "Anna", own: true }, laps: laps.slice(0, 5), stints: [stint(1, ["session_start"], [1, 2, 3, 4, 5])], session_note: null };
answers["stints/session"] = session;
answers["team-races"] = { races: [{ ...race().race, drivers: ["Bert"], waiting: 0 }], teams: [{ id: 9, name: "HyperMotion" }] };
await open("/stints/lap/1");
const before = calls.filter((c) => c.path === "team-races").length;
app().querySelector("[data-race-box]").click();
await settle(60);
assert.equal(calls.filter((c) => c.path === "team-races").length, before + 1, "asked only when pressed");
assert.deepEqual(last("GET", "team-races").query, { lap_id: "1" });
assert.match(app().querySelector(".race-box").textContent, de ? /sieht das ganze Team alle deine Runden/ : /the whole team sees all your laps/);
answers["POST team-races/4/parts"] = [409, { detail: { code: "other_car", message: "x" } }];
app().querySelector("[data-join='4']").click();
await settle(60);
assert.match(text(), de ? /Das war ein anderes Auto: LMU/ : /This was another car: LMU/);
assert.deepEqual(last("POST", "team-races/4/parts").body, { lap_id: 1 });
answers["POST team-races"] = [201, { id: 4 }];
app().querySelector("#raceName").value = "  Fuji 6 h ";
app().querySelector("[data-make-race]").click();
await settle(200);
assert.deepEqual(last("POST", "team-races").body, { lap_id: 1, team_id: 9, name: "Fuji 6 h" });
assert.equal(dom.window.location.pathname, "/team-races/4");
// somebody else's session has no such button
answers["stints/session"] = { ...session, driver: { id: 2, name: "Bert", own: false }, partial: true };
await open("/stints/lap/2");
assert.ok(!app().querySelector("[data-race-box]"));

// ---------------------------------------------------------------- an admin with his own account
const { adminStore, ADMIN_SESSION } = await import("../../web/js/core/admin_store.js");
const gate = await import("../../web/js/pages/admin_accounts.js");
answers["accounts/me"] = { driver_id: 1, display_name: "Anna", is_admin: false };
await open("/admin");
assert.ok(app().querySelector("#adminToken") && !app().querySelector("[data-admin-account]"), "nobody is told about a way he does not have");
answers["accounts/me"] = { driver_id: 1, display_name: "Anna", is_admin: true };
await open("/download");
await open("/admin");
answers["accounts/identities"] = { has_password: true, linked: [], proven: false };
answers["auth/identities"] = answers["accounts/identities"];
answers["POST admin/session"] = (body) => (body.current_password === "right" ? { role: "admin", hours: 8 } : [403, { code: "reauth_required", detail: "Please confirm" }]);
app().querySelector("[data-admin-account] .btn").click();
await settle(80);
const password = app().querySelector("[data-admin-account] input[type=password]");
assert.ok(password, "asked who he is first");
password.value = "right";
password.closest("form").dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true }));
await settle(80);
assert.equal(adminStore.getToken(), ADMIN_SESSION);
assert.deepEqual(last("POST", "admin/session").body, { current_password: "right" });

Object.assign(answers, { "admin/reports": [], "admin/review": [], "admin/track-limits/rules": { rules: [], invalidating_heuristics: [] },
  "admin/review/groups": { groups: [], own_rules: { enabled: true, laps: 2 }, auto_release: { enabled: false, days: 7 }, auto_released: [], data_hints: [] } });
await open("/download");
await open("/admin");
assert.deepEqual([...app().querySelectorAll("[data-tab]")].map((b) => b.dataset.tab), ["Reports", "Review"]);
assert.equal(last("GET", "admin/reports").headers["X-Admin-Session"], "1");
assert.ok(!("X-Admin-Token" in last("GET", "admin/reports").headers), "the marker never travels as a token");
app().querySelector("[data-tab=Review]").click();
await settle(80);
assert.ok(app().querySelector("[data-review-groups]") && !app().querySelector("[data-own-rules-card]") && !app().querySelector("[data-auto-release]") && !app().querySelector("[data-cleanup-card]"));
adminStore.clear();

// the head admin: everything, and who is an admin
adminStore.setToken("the real token");
Object.assign(answers, { "admin/access": { role: "head", token_problem: null, min_length: 32, placeholder_settings: [] }, "admin/client-versions": null,
  "admin/drivers": [{ driver_id: 2, display_name: "Bert", is_locked: false, total_laps: 3, llm_access: false, is_admin: false, devices: [] }], "health": { status: "ok", db_ok: true }, "admin/sample": { laps: [] } });
await open("/download");
await open("/admin");
assert.equal(app().querySelectorAll("[data-tab]").length, 9);
app().querySelector("[data-tab=Drivers]").click();
await settle(80);
answers["PUT admin/drivers/2/admin"] = { driver_id: 2, is_admin: true };
app().querySelector("[data-admin='2']").click();
await settle(60);
assert.deepEqual(last("PUT", "admin/drivers/2/admin").body, { enabled: true });
assert.equal(last("PUT", "admin/drivers/2/admin").headers["X-Admin-Token"], "the real token");

// the sample: the address of a comparison, nothing else
assert.deepEqual(gate.lapsOfAddress("https://garage16.de/analysis/12/vs/34?c=5"), [12, 34]);
assert.equal(gate.lapsOfAddress("/analysis/12"), null);
app().querySelector("[data-tab=System]").click();
await settle(80);
answers["PUT admin/sample"] = (body) => (body.laps[0] === 12 ? { laps: body.laps } : [409, { detail: { code: "sample", message: "Both laps have to count." } }]);
const save = async (value) => { app().querySelector("#sampleAddress").value = value; app().querySelector("[data-sample-save]").click(); await settle(50); };
await save("nonsense");
assert.ok(!last("PUT", "admin/sample"));
await save("/analysis/13/vs/34");
assert.match(text(), de ? /Beide Runden müssen zählen/ : /Both laps have to count/);
await save("/analysis/12/vs/34");
assert.ok(app().querySelector("[data-sample] a[href='/analysis/12/vs/34']"));

// ---------------------------------------------------------------- a visitor
adminStore.clear();
store.signOut();
answers["public/sample"] = { a: 12, b: 34 };
await open("/");
assert.equal(app().querySelector("a[data-sample]").getAttribute("href"), "/analysis/12/vs/34");
let asked = calls.length;
await open("/analysis/12/vs/35");
assert.ok(app().querySelector(".sample-link a[href='/analysis/12/vs/34']"));
assert.ok(!calls.slice(asked).some((c) => c.path.startsWith("analysis/")), "another lap is not even asked for");
asked = calls.length;
answers["public/analysis/channels"] = { channels: [] };
await open("/analysis/12/vs/34");
assert.ok(app().querySelector("[data-sample]"));
const compare = calls.slice(asked).find((c) => c.path === "analysis/compare");
assert.ok(compare && !compare.headers.Authorization && compare.query.lap_a === "12" && compare.query.lap_b === "34");
answers["public/sample"] = { a: null, b: null };
await open("/stints");
await open("/analysis/12/vs/34");
assert.ok(!app().querySelector(".sample-link") && app().querySelector("a[href^='/account?next=']"));
console.log(`V1211_RACES_ADMINS_SAMPLE-${lang.toUpperCase()}-OK`);
process.exit(0);
