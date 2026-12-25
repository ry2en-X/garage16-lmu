// V1.1 (A1/A4): a measured lap time and LMU's version in the lap analysis, and the hint at the delta.
import assert from "node:assert/strict";

globalThis.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const { deltaNotes } = await import("../../web/js/analysis/insights.js");
const { isMeasured, lmuVersionText } = await import("../../web/js/analysis/model.js");
const { initLanguage, setLanguage } = await import("../../web/js/core/i18n.js");

const laps = (a, b) => ({ laps: { a: { game_version: a }, b: b === undefined ? null : { game_version: b } } });

assert.deepEqual(deltaNotes(laps(1410, 1500)), ["Different LMU versions (1410 and 1500): part of the difference may come from the game."]);
for (const same of [laps(1410, 1410), laps(1410, null), laps(null, 1500), laps(null, null), laps(1410)]) {
  assert.deepEqual(deltaNotes(same), [], "the same or an unknown version says nothing");
}

assert.equal(isMeasured({ lap_time_source: "measured" }), true);
for (const lap of [null, {}, { lap_time_source: "lmu" }]) assert.equal(isMeasured(lap), false);
assert.equal(lmuVersionText({ game_version: 1410 }), "LMU version 1410", "only the number");
assert.equal(lmuVersionText({ game_version: null }), "LMU version unknown");

setLanguage("de");
await initLanguage();
assert.equal(lmuVersionText({}), "LMU-Version unbekannt");
assert.match(deltaNotes(laps(1410, 1500))[0], /^Verschiedene LMU-Versionen \(1410 und 1500\)/);

console.log("V110_LAP_SOURCE-OK");
