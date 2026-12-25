// V1.1 A6: on a phone only pace and the laps start open in the Stint Analyzer; a chart in a folded section is
// drawn when the section is opened. A wide screen draws everything at once, as before. jsdom, no server.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";

const dom = new JSDOM(`<!doctype html><body></body>`, { url: "http://localhost/", pretendToBeVisual: true });
for (const k of ["window", "document", "localStorage", "sessionStorage", "history", "location"]) globalThis[k] = dom.window[k];
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
let narrow = true;
dom.window.matchMedia = () => ({ matches: narrow, addEventListener() {}, removeEventListener() {} });

const ui = await import("../../web/js/stints/ui.js");
const { isOpen } = await import("../../web/js/pages/stints.js");
const { renderGrid } = await import("../../web/js/analysis/grid.js");

const node = (id) => ui.card("Title", [], { id });
const data = { session_type: 10 };
for (const [id, open] of [["stint-pace", true], ["stint-laps", true], ["stint-tyres", false], ["stint-fuel", false]]) {
  assert.equal(isOpen(node(id), data, { open: {} }), open, id);
}
assert.equal(isOpen(node("stint-tyres"), data, { open: { "stint-tyres": true } }), true, "what the visitor opened");

let drawn = 0;
const slot = document.createElement("div");
slot.className = "stint-lazy";
slot.draw = () => { drawn += 1; slot.remove(); };
const section = ui.card("Tyres", [slot], { id: "stint-tyres" });
ui.makeCollapsible(section, true);
assert.equal(drawn, 0, "folded: not drawn");
const button = section.querySelector("button");
assert.equal(button.getAttribute("aria-expanded"), "false");
button.click();
assert.equal(drawn, 1);
assert.equal(button.getAttribute("aria-expanded"), "true");

// the tiles of the lap analysis
const opened = new Set();
const host = document.createElement("div");
const layout = { widgets: [{ id: "w1", type: "nothing", size: "large", x: 0, y: 0, w: 12, h: 4 }] };
renderGrid(host, layout, {}, { catalog: { channels: [] }, fold: { has: () => true, isOpen: () => false, set: (w, open) => opened.add(`${w.id}:${open}`) } });
const tile = host.querySelector(".awin__fold");
const body = host.querySelector(".awin__body");
assert.equal(tile.getAttribute("aria-expanded"), "false");
assert.ok(body.hidden && !body.childNodes.length, "folded tile: nothing drawn");
tile.click();
assert.ok(!body.hidden && body.childNodes.length, "drawn when opened");
assert.ok(opened.has("w1:true"));

narrow = false;
assert.equal(isOpen(node("stint-tyres"), data, { open: {} }), true, "wide screen: as before");

console.log("V110_PHONE_FOLDING-OK");
