// V1.0.6 WP-11 (A5) — the tolerance for "table total = header" grows with the number of parts (each one rounded
// to 1 ms) and is capped, so a real difference stays visible.
import assert from "node:assert/strict";
import { formatDelta, reconcileTotal, totalNoise } from "../../web/js/analysis/model.js";

// the cases of the audit (real laps, read only): 8 corners, sum -1.373 against the head -1.375
assert.equal(reconcileTotal(-1.373, -1.375, 8), -1.375, "8 corners: 2 ms is rounding");
assert.equal(formatDelta(reconcileTotal(-1.373, -1.375, 8)), "−1.375");
assert.equal(reconcileTotal(1.229, 1.230, 3), 1.230);
// grows with the parts, never below one part's worth, capped
assert.ok(totalNoise(8) > totalNoise(3) && totalNoise(20) >= totalNoise(12));
assert.equal(totalNoise(0), totalNoise(1));
assert.equal(totalNoise(500), 0.010, "capped");
// a real deviation stays visible, also with many corners
assert.equal(reconcileTotal(1.500, 1.480, 20), 1.500, "20 ms off is not rounding");
assert.equal(reconcileTotal(1.45, 1.401, 3), 1.45);
assert.equal(reconcileTotal(0.5, NaN, 8), 0.5);
// default (no part count): as strict as one part
assert.equal(reconcileTotal(1.4018, 1.401), 1.401);
assert.equal(reconcileTotal(1.4030, 1.401), 1.4030);

// simulation: true parts, each rounded to 1 ms, the head rounded to 1 ms — what the server delivers
let seed = 20261216;
const rnd = () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);
for (const n of [3, 8, 12, 20]) {
  let outside = 0;
  const runs = 4000;
  for (let k = 0; k < runs; k++) {
    let truth = 0, sum = 0;
    for (let i = 0; i < n; i++) {
      const d = rnd() * 0.6 - 0.2;
      truth += d;
      sum += Math.round(d * 1000) / 1000;
    }
    const head = Math.round(truth * 1000) / 1000;
    if (reconcileTotal(sum, head, n) !== head) outside++;
  }
  assert.ok(outside / runs < 0.01, `n=${n}: ${outside} of ${runs} not reconciled`);
}
console.log("V106_WP11_TOTAL_TOLERANCE-OK");
