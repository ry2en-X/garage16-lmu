// V1.0.7 — the circuit page: the record of every class per layout, my gap to it, the class filter in the address;
// and /stints/<track>/<day> finds its session.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="app"></div></body>`, { url: "http://localhost/circuits?class=gt3", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.HTMLCanvasElement.prototype.getContext = () => null;
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");
const session = JSON.stringify({ driverId: 1, displayName: "Me", viaCookie: true });
dom.window.localStorage.setItem("lmu_garage_session", session);

const record = (car_class, lap_id, lap_time, driver_id, driver_name, car_model) => ({ car_class, lap_id, lap_time, driver_id, driver_name, car_model });
const LE_MANS = {
  track_name: "Circuit de la Sarthe", lap_count: 241, driver_count: 5, classes: [],
  records: [record("Hypercar", 3162, 203.897, 5, "Daniele", "Ferrari 499P"), record("LMP3", 977, 225.273, 1, "Me", "Duqueine D09 P3"),
    record("GT3", 306, 235.765, 7, "Murat", "BMW M4 GT3")],
};
LE_MANS.fastest = LE_MANS.records[0];
const MONZA = { track_name: "Monza", lap_count: 400, driver_count: 4, classes: [], records: [record("LMP2 ELMS", 9, 99.5, 7, "Murat", "Oreca 07")] };
const KNOWN = ["Hypercar", "LMP2 WEC", "LMP2 ELMS", "LMP3", "GTE", "GT3"];
let venues = [{ venue: "Le Mans", lap_count: 241, layouts: [LE_MANS] }, { venue: "Monza", lap_count: 400, layouts: [MONZA] }, { venue: "Spa", lap_count: 0, layouts: [] }];
let classes = KNOWN;
const calls = [];
globalThis.fetch = async (url) => {
  calls.push(String(url));
  const u = new URL(url, "http://x");
  const json = (body) => ({ ok: true, status: 200, json: async () => body });
  if (u.pathname.endsWith("/public/circuits")) return json({ venues, classes });
  if (u.pathname.endsWith("/circuits/cards")) {
    const own = { id: 50, lap_time: 207.0, car_model: "Porsche 963" };
    return json({ tracks: { "Circuit de la Sarthe": { outline: null, error: "none", status: 404, my_best: own,
      my_class_bests: { Hypercar: own, LMP3: { id: 977, lap_time: 225.273 } } },
      Monza: { outline: null, error: "none", status: 404, my_best: null, my_class_bests: {} } } });
  }
  if (u.pathname.endsWith("/catalog/tracks")) return json(["Fuji Speedway"]);
  if (u.pathname.endsWith("/stints/sessions")) return json({ sessions: SESSIONS });
  throw new Error(`unexpected ${url}`);
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const { renderCircuits, classChoices, layoutRecords } = await import("../../web/js/pages/circuits.js");
async function draw() {
  const app = document.getElementById("app");
  app.innerHTML = "";
  await renderCircuits(app);
  await wait(60);
  return app;
}
const rows = (root) => [...root.querySelectorAll(".circuit__records tbody tr")];
const cards = (root) => [...root.querySelectorAll(".circuit h2")].map((h) => h.textContent);

// --- the filter from the address
let app = await draw();
const buttons = () => [...app.querySelectorAll(".class-filter button")];
const chosen = () => buttons().filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.value);
const choose = (value) => buttons().find((b) => b.value === value).click();
assert.deepEqual(chosen(), ["gt3"], "the class of a shared address is chosen");
const stripes = (root) => [...root.querySelectorAll(".circuit__stripe")].map((s) => [...s.children].map((c) => c.dataset.color));
assert.deepEqual(stripes(app), [["gt3"], []]);
assert.deepEqual(rows(app).map((r) => r.dataset.class), ["GT3"]);
assert.deepEqual(cards(app), ["Le Mans", "Monza", "Not driven yet"], "tracks with a GT3 record first, although Monza has more laps");
assert.ok(app.textContent.includes("No GT3 record here yet."));

// --- all classes: a click needs no new request
const before = calls.filter((c) => c.includes("/public/circuits")).length;
choose("gt3");                       // a second click on the chosen class: all of them again
await wait(60);
assert.equal(calls.filter((c) => c.includes("/public/circuits")).length, before);
assert.equal(dom.window.location.pathname + dom.window.location.search, "/circuits");
assert.deepEqual(cards(app), ["Monza", "Le Mans", "Not driven yet"]);
const leMans = [...app.querySelectorAll(".circuit")][1];
assert.deepEqual(rows(leMans).map((r) => r.dataset.class), ["Hypercar", "LMP3", "GT3"]);
const [hyper, lmp3, gt3] = rows(leMans);
assert.ok(hyper.textContent.includes("3:23.897") && hyper.textContent.includes("Daniele") && hyper.textContent.includes("Ferrari 499P"));
assert.ok(hyper.textContent.includes("3:27.000") && hyper.textContent.includes("+3.103 s"), hyper.textContent);
const hrefs = [...hyper.querySelectorAll("a")].map((a) => a.getAttribute("href"));
assert.deepEqual(hrefs, ["/leaderboard/circuit-de-la-sarthe/hypercar", "/analysis/3162", "/analysis/50/vs/3162", "/driver/daniele"]);
assert.ok(lmp3.textContent.includes("Your record") && !lmp3.textContent.includes("Compare"));
assert.ok(!gt3.textContent.includes("You") && !gt3.querySelector(".circuit__compare"), "no lap of mine in that class: nothing to compare");
assert.deepEqual([...leMans.querySelectorAll(".circuit__open .class-dot")].map((d) => [d.textContent, d.dataset.color]),
  [["LMP2 WEC", "lmp2-wec"], ["LMP2 ELMS", "lmp2-elms"], ["GTE", "gte"]]);
assert.ok(!buttons().map((b) => b.textContent).includes("LMP2"), "V1.0.9: no class of its own any more");
// every class has its colour: the row, the stripe on the card, and a rule in the stylesheet for each of LMU's classes
assert.equal(hyper.dataset.color, "hypercar");
assert.deepEqual(stripes(app), [["lmp2-elms"], ["hypercar", "lmp3", "gt3"]]);
const { readFileSync } = await import("node:fs");
const { fileURLToPath } = await import("node:url");
const css = readFileSync(fileURLToPath(new URL("../../web/css/styles.css", import.meta.url)), "utf8");
for (const b of buttons().filter((x) => x.value)) assert.ok(css.includes(`[data-color="${b.value}"] { --class: var(--class-${b.value}); }`), b.value);

// --- choosing a class puts it into the address
choose("lmp2-elms");
assert.equal(dom.window.location.search, "?class=lmp2-elms");
assert.deepEqual(rows(app).map((r) => r.dataset.class), ["LMP2 ELMS"]);

// --- order of the choices, an older server
assert.deepEqual(classChoices(KNOWN, [{ layouts: [MONZA] }]), ["Hypercar", "LMP2 WEC", "LMP2 ELMS", "LMP3", "GTE", "GT3"]);
assert.deepEqual(classChoices(["GT3"], [{ layouts: [{ records: [{ car_class: "Cup" }] }] }]), ["GT3", "Cup"]);
assert.deepEqual(layoutRecords({ fastest: { car_class: "GT3" } }), [{ car_class: "GT3" }]);
assert.deepEqual(layoutRecords({ fastest: null }), []);
classes = undefined;
venues = [{ venue: "Le Mans", lap_count: 2, layouts: [{ track_name: "Le Mans", lap_count: 2, driver_count: 1, classes: ["Hypercar"], fastest: LE_MANS.records[0] }] }];
dom.window.history.replaceState(null, "", "/circuits?class=nonsense");
app = await draw();
assert.deepEqual(chosen(), [""], "an unknown class in the address shows all");
assert.equal(rows(app).length, 1);

// --- the day in an address of the Stint Analyzer
const { ROUTES, localDay } = await import("../../web/js/core/routes.js");
const at = new Date(2026, 9, 5, 21, 30).getTime() / 1000;
const SESSIONS = [{ key_lap_id: 3, started: at + 86400 }, { key_lap_id: 2, started: at }, { key_lap_id: 1, started: at - 7200 }];
assert.equal(localDay(at), "2026-10-05");
assert.equal(localDay(null), "");
const stints = ROUTES.find((r) => r.name === "stints");
const lapOf = async (date) => (await stints.query({ track: "fuji-speedway", date }, "")).get("lap");
assert.equal(await lapOf("2026-10-05"), "1", "the first session of that day");
assert.equal(await lapOf("2026-10-05-2"), "2");
assert.equal(await lapOf("2026-10-04"), null);
assert.ok(calls.at(-1).includes("until_day=2026-10-04"));

console.log("V107_CIRCUITS-OK");
