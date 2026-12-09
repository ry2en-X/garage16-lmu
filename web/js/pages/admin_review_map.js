// pages/admin_review_map.js — V1.0.5: the map of a review group. Pure functions (no DOM, no imports):
// the outline of a layout (server/api/v1/circuits.py: x, y per grid point, grid {start, step}) and the
// places on the lap (metres) -> an SVG path and the marker positions.

/** Index of the outline point that belongs to a lap distance. */
export function indexForDistance(grid, distance) {
  if (!grid || !(grid.step > 0)) return 0;
  return Math.round((distance - grid.start) / grid.step);
}

/**
 * @returns {{path: string, markers: {x:number,y:number,at:number}[], width:number, height:number} | null}
 */
export function mapGeometry(outline, places, width = 280, height = 170, pad = 12) {
  if (!outline || !Array.isArray(outline.x) || !Array.isArray(outline.y) || outline.x.length < 2) return null;
  const pts = outline.x.map((x, i) => [x, outline.y[i]]);
  const ok = pts.filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
  if (ok.length < 2) return null;
  const xs = ok.map((p) => p[0]);
  const ys = ok.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const scale = Math.min((width - 2 * pad) / ((maxX - minX) || 1), (height - 2 * pad) / ((maxY - minY) || 1));
  const offX = (width - (maxX - minX) * scale) / 2, offY = (height - (maxY - minY) * scale) / 2;
  // the outline's y axis points "up" on the map, an SVG's down
  const px = (x) => offX + (x - minX) * scale;
  const py = (y) => height - (offY + (y - minY) * scale);
  let path = "";
  let pen = false;
  for (const [x, y] of pts) {
    if (!Number.isFinite(x) || !Number.isFinite(y)) { pen = false; continue; }
    path += `${pen ? "L" : "M"}${px(x).toFixed(1)} ${py(y).toFixed(1)}`;
    pen = true;
  }
  const markers = [];
  for (const at of places || []) {
    const i = Math.min(Math.max(indexForDistance(outline.grid, at), 0), pts.length - 1);
    const [x, y] = pts[i];
    if (Number.isFinite(x) && Number.isFinite(y)) markers.push({ x: +px(x).toFixed(1), y: +py(y).toFixed(1), at });
  }
  return { path, markers, width, height };
}
