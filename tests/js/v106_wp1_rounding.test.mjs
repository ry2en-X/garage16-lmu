// V1.0.6 WP-1 — one value, one rounding: the corner total and the sector total follow the lap-time difference
// when they only differ by rounding noise; the consistency figure is shown with the same decimals in tile and sentence.
import assert from "node:assert/strict";
import { formatDelta, lapDifference, reconcileTotal } from "../../web/js/analysis/model.js";
import { sectorTable } from "../../web/js/analysis/insights.js";

const data = { laps: { a: { lap_time: 100.4014, sector_times: [30.1004, 35.2, 35.1017] }, b: { lap_time: 99.0, sector_times: [30.0, 35.0, 34.0] } } };
assert.equal(formatDelta(lapDifference(data)), "+1.401");
// corners sum to 1.4018 -> "+1.402" before; now the head's value
assert.equal(formatDelta(reconcileTotal(1.4018, lapDifference(data))), "+1.401");
// a real gap (uncalibrated delta) is NOT hidden
assert.equal(formatDelta(reconcileTotal(1.45, lapDifference(data))), "+1.450");
assert.ok(Number.isNaN(lapDifference({ laps: { a: {}, b: {} } })));
assert.equal(reconcileTotal(0.5, NaN), 0.5);
// sectors from times: 0.1004 + 0.2 + 1.1017 = 1.4021 -> the lap difference
const table = sectorTable(data);
assert.equal(formatDelta(table.total), "+1.401");
assert.equal(table.rows.length, 3);

// consistency: "± 0.699 s" in the tile, the sentence says the same
const { default: fs } = await import("node:fs");
const src = fs.readFileSync(new URL("../../web/js/stints/section_summary.js", import.meta.url), "utf8");
assert.ok(!/sigma\.toFixed\(2\)/.test(src), "tile and sentence round the consistency alike");
console.log("V106_WP1_ROUNDING-OK");
