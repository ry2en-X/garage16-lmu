// V1.0.8 — a car class has the same colour on every page, and its name is always written.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const dom = new JSDOM("<!doctype html><body></body>", { url: "http://localhost/" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");

const { classDot } = await import("../../web/js/core/class_mark.js");
const css = readFileSync(fileURLToPath(new URL("../../web/css/styles.css", import.meta.url)), "utf8");
for (const [name, color] of [["Hypercar", "hypercar"], ["LMP2 WEC", "lmp2-wec"], ["LMP2 ELMS", "lmp2-elms"], ["LMP3", "lmp3"], ["GTE", "gte"], ["GT3", "gt3"], ["NASCAR", "nascar"]]) {
  const dot = classDot(name);
  assert.equal(dot.textContent, name);
  assert.equal(dot.dataset.color, color);
  assert.ok(css.includes(`[data-color="${color}"] {`), color);
}
assert.equal(classDot(null), "—");
assert.equal(classDot("Some Cup").dataset.color, "some-cup", "an unknown class is grey, see [data-color]");

// the driver page's row: the class column, and nothing else, carries the mark
const { recordRow } = await import("../../web/js/pages/driver.js");
const row = recordRow({ car_model: "BMW M4 GT3", car_class: "GT3", lap_time: 99.5, class_best_time: 99.5, set_at: "2026-12-22T10:00:00Z" });
assert.deepEqual([...row.children].map((td) => td.querySelectorAll(".class-dot").length), [0, 1, 0, 0, 0]);
assert.equal(recordRow({ car_model: "X", car_class: null, lap_time: 99.5, set_at: null }).children[1].textContent, "—");

console.log("V108_CLASS_MARK-OK");
