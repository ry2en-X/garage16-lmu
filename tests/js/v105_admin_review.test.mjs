import assert from "node:assert/strict";
import { mapGeometry, indexForDistance } from "../../web/js/pages/admin_review_map.js";

const outline = { x: [0, 100, 100, 0, null, 0], y: [0, 0, 50, 50, null, 0], grid: { start: 0, step: 10, count: 6 } };
assert.equal(indexForDistance(outline.grid, 25), 3);
const geo = mapGeometry(outline, [10, 20, 9999], 280, 170);
assert.ok(geo.path.startsWith("M") && geo.path.includes("L"));
assert.equal(geo.markers.length, 3);
assert.ok(geo.markers.every((m) => m.x >= 0 && m.x <= 280 && m.y >= 0 && m.y <= 170));
assert.equal(geo.markers[0].at, 10);
assert.equal(mapGeometry(null, []), null);
assert.equal(mapGeometry({ x: [1], y: [1] }, []), null);
// a gap (null) lifts the pen: a new "M"
assert.ok((geo.path.match(/M/g) || []).length >= 2);
console.log("V105_ADMIN_REVIEW-OK");
