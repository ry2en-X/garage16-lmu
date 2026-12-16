// V1.0.6 WP-6 — the brake-balance hint from the server's lock-up history:
//   the server delivers /analysis/events -> "lock_history" ({laps, events: [{wheel, at, count}]}); the coaching
//   view turns it into the history of ONE corner. >= 3 of the last 5 laps at the same spot: brake bias;
//   everything else (no history, too few laps, another wheel, another corner): the cautious driving hint.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body><div id="root"></div></body>`, { url: "http://localhost/analysis", pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
globalThis.getComputedStyle = dom.window.getComputedStyle.bind(dom.window);
globalThis.history = dom.window.history;
globalThis.location = dom.window.location;
dom.window.GARAGE16_API_BASE_URL = "";

const { cornerHints, coachingPlan, lockHistoryForCorner, renderCoaching } = await import("../../web/js/analysis/coaching.js");
const vals = (brake, min, throttle, exit) => ({ brake, min, throttle, exit, res: {} });
const corner = { n: 3, start: 900, end: 1500, apex: 1100, delta: 0.2, a: vals(1000, 95, 1400, 156), b: vals(1000, 95, 1400, 156) };
const other = { n: 4, start: 2000, end: 2600, apex: 2200, delta: 0.0, a: vals(2100, 95, 2500, 156), b: vals(2100, 95, 2500, 156) };
const lockups = [{ at: 1050.2, wheel: "fr", peak: -40 }, { at: 2100, wheel: "rl", peak: -30 }];
const history = { laps: 5, of: 5, min: 3, events: [{ wheel: "fr", at: 1050.2, count: 3 }, { wheel: "rl", at: 2100, count: 1 }] };

// per corner: only the lock-ups inside it, the largest count per wheel
assert.deepEqual(lockHistoryForCorner(history, lockups, corner), { laps: 5, wheels: { fr: 3 } });
assert.deepEqual(lockHistoryForCorner(history, lockups, other), { laps: 5, wheels: { rl: 1 } });
assert.equal(lockHistoryForCorner(history, [], corner), null, "no lock-up in the corner");
assert.equal(lockHistoryForCorner(null, lockups, corner), null, "the server delivered no history");
assert.equal(lockHistoryForCorner({ laps: 0, events: [] }, lockups, corner), null);
assert.equal(lockHistoryForCorner({ laps: 5 }, lockups, corner), null, "no events list");
assert.equal(lockHistoryForCorner({ laps: 5, events: [{ wheel: "fl", at: 1050.2, count: 4 }] }, lockups, corner), null, "another wheel");
assert.equal(lockHistoryForCorner({ laps: 5, events: [{ wheel: "fr", at: 1200, count: 4 }] }, lockups, corner), null, "not the same lock-up of Lap 1");
assert.deepEqual(lockHistoryForCorner({ laps: 5, events: [{ wheel: "fr", at: 1050.2, count: 2 }, { wheel: "fr", at: 1050.4, count: 4 }] },
  [{ at: 1050.2, wheel: "fr" }, { at: 1050.4, wheel: "fr" }], corner), { laps: 5, wheels: { fr: 4 } });

// the hints: 3 of 5 -> brake bias, 2 of 5 -> the driving hint
const three = coachingPlan([corner], lockups, (c) => lockHistoryForCorner(history, lockups, c));
assert.equal(three.losses[0].hints.find((h) => h.kind.startsWith("lockup")).kind, "lockup_setup");
assert.match(three.losses[0].hints.find((h) => h.kind === "lockup_setup").text, /in 3 of your last 5 laps — less brake pressure, or move the brake bias to the rear\./);
const two = { ...history, events: [{ wheel: "fr", at: 1050.2, count: 2 }] };
const twoPlan = coachingPlan([corner], lockups, (c) => lockHistoryForCorner(two, lockups, c));
assert.equal(twoPlan.losses[0].hints.find((h) => h.kind.startsWith("lockup")).kind, "lockup");
assert.ok(!/bias/i.test(twoPlan.losses[0].hints.find((h) => h.kind === "lockup").text));
const none = coachingPlan([corner], lockups, (c) => lockHistoryForCorner(null, lockups, c));
assert.equal(none.losses[0].hints.find((h) => h.kind.startsWith("lockup")).kind, "lockup", "not computed: the cautious hint");
// only three laps in the window, all three locked: 3 of 3 is at least 3 of the last 5
const short = { laps: 3, events: [{ wheel: "fr", at: 1050.2, count: 3 }] };
assert.equal(cornerHints(corner, [lockups[0]], lockHistoryForCorner(short, lockups, corner)).pop().kind, "lockup_setup");

// the view itself: the events answer's lock_history decides which of the two hints is shown
const view = (events) => renderCoaching({ type: "coaching" }, {
  baseData: { laps: { a: { id: 1 }, b: { id: 2 } }, corners: [corner] },
  events: { get: () => events, subscribe: () => () => {} },
  state: {}, selection: null, history: null,
}).element.textContent.replace(/\s+/g, " ");
const wheelsA = { a: [{ type: "lockup", wheel: "fr", at: 1050.2, peak: -40 }] };
assert.match(view({ wheels: wheelsA, lock_history: { laps: 5, of: 5, min: 3, events: [{ wheel: "fr", at: 1050.2, count: 4 }] } }),
  /FR locks in this braking zone in 4 of your last 5 laps — less brake pressure, or move the brake bias to the rear\./);
assert.match(view({ wheels: wheelsA, lock_history: { laps: 5, of: 5, min: 3, events: [{ wheel: "fr", at: 1050.2, count: 2 }] } }),
  /FR locks in the braking zone at 1\.05 km — press the brake a little less hard/);
assert.match(view({ wheels: wheelsA, lock_history: null }), /FR locks in the braking zone at 1\.05 km/, "no history from the server: cautious hint");
assert.match(view({ wheels: wheelsA }), /FR locks in the braking zone at 1\.05 km/, "an older server without the field");
assert.match(view(null), /Where to find time/, "no events at all: no crash");

console.log("V106_WP6_LOCK_HISTORY-OK");
