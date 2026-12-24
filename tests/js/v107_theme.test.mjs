// V1.0.7 — the light look: decided before the first paint, chart colours that can be read on white, saved default
// colours that follow the theme, the switch in the menu.
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const read = (path) => readFileSync(fileURLToPath(new URL(path, import.meta.url)), "utf8");
const boot = read("../../web/js/theme_boot.js");
const page = `<!doctype html><html><head><meta name="theme-color" content="#14171A"></head><body></body></html>`;

function themeFor(choice, systemIsLight) {
  const dom = new JSDOM(page, { url: "http://localhost/", runScripts: "outside-only" });
  if (choice) dom.window.localStorage.setItem("garage16_theme", choice);
  dom.window.matchMedia = () => ({ matches: systemIsLight });
  dom.window.eval(boot);
  return [dom.window.document.documentElement.getAttribute("data-theme"), dom.window.document.querySelector("meta").content];
}
assert.deepEqual(themeFor(null, true), [null, "#14171A"], "without a choice the website stays dark");
assert.deepEqual(themeFor("dark", true), [null, "#14171A"]);
assert.deepEqual(themeFor("light", false), ["light", "#F1F3F4"]);
assert.deepEqual(themeFor("auto", true), ["light", "#F1F3F4"]);
assert.deepEqual(themeFor("auto", false), [null, "#14171A"]);
const index = read("../../web/index.html");
assert.ok(index.indexOf("theme_boot.js") > 0 && index.indexOf("theme_boot.js") < index.indexOf("css/styles.css"), "before the stylesheet");

// --- the page in the light theme
const dom = new JSDOM(page, { url: "http://localhost/" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.localStorage.setItem("garage16_language", "en");
const theme = await import("../../web/js/core/theme.js");
assert.equal(theme.ink("#E0472B"), "#E0472B", "dark: untouched");
assert.equal(theme.savedInk("#14171a"), "#ecedee", "a default saved in the light theme");
document.documentElement.setAttribute("data-theme", "light");
assert.equal(theme.ink("#E0472B"), "#c2341b");
assert.equal(theme.ink("#123456"), "#123456", "an unknown colour stays");
assert.equal(theme.savedInk("#ecedee"), "#14171a", "white on white would be invisible");
assert.equal(theme.savedInk("#5fc9c2"), "#5fc9c2", "the driver's own choice stays");

const model = await import("../../web/js/analysis/model.js");
assert.equal(model.LAP_COLORS.a, "#c2341b");
model.applyColors({ a: "#e0472b", delta: "#ecedee", b: "#00aa00" });
assert.deepEqual({ ...model.LAP_COLORS }, { a: "#c2341b", b: "#00aa00", delta: "#14171a" });

// --- readable: every line colour at least 3 : 1 on both backgrounds of the light theme
const css = read("../../web/css/styles.css");
const block = css.slice(css.indexOf(':root[data-theme="light"]'), css.indexOf("}", css.indexOf(':root[data-theme="light"]')));
const value = (name) => new RegExp(`--${name}: (#[0-9A-F]{6});`, "i").exec(block)[1];
const luminance = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  .reduce((sum, v, k) => sum + v * [0.2126, 0.7152, 0.0722][k], 0);
const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
const AREAS = new Set(["#2c3136", "#33383d", "#1b261d", "#5a6068"]);   // grid lines, asphalt, grass, "left out"
for (const [dark, light] of Object.entries(theme.LIGHT_OF)) {
  if (AREAS.has(dark)) continue;
  for (const back of [value("panel"), value("asphalt")]) assert.ok(contrast(light, back) >= 3, `${light} on ${back}`);
}
for (const name of ["text", "text-muted", "signal", "valid", "gold", "error-text", "warn", "bad", "caution", "best", "team", "class-hypercar", "class-lmp2-wec", "class-lmp2-elms", "class-lmp2", "class-lmp3", "class-gte", "class-gt3"]) {
  for (const back of ["panel", "asphalt"]) assert.ok(contrast(value(name), value(back)) >= 4.5, `--${name} on --${back}: ${contrast(value(name), value(back)).toFixed(2)}`);
}
// both themes define the same colours
const names = (text) => [...text.matchAll(/--([a-z0-9-]+):/g)].map((m) => m[1]).filter((n) => !n.startsWith("font") && n !== "radius").sort();
const root = css.slice(css.indexOf(":root {"), css.indexOf("}", css.indexOf(":root {")));
assert.deepEqual(names(block), names(root));

// --- the switch
let reloads = 0;
theme._hooks.reload = () => { reloads += 1; };
const wrap = theme.createThemeSwitch();
const buttons = [...wrap.querySelectorAll("button")];
assert.deepEqual(buttons.map((b) => [b.textContent, b.getAttribute("aria-pressed")]), [["Dark", "true"], ["Light", "false"], ["Auto", "false"]]);
buttons[0].click();
assert.equal(reloads, 0, "already chosen");
buttons[1].click();
assert.equal(reloads, 1);
assert.equal(theme.themeChoice(), "light");
dom.window.localStorage.setItem("garage16_theme", "pink");
assert.equal(theme.themeChoice(), "dark");
globalThis.localStorage = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };
assert.equal(theme.themeChoice(), "dark");
theme.createThemeSwitch().querySelectorAll("button")[1].click();
assert.equal(reloads, 1, "nothing can be kept: no pointless reload");

console.log("V107_THEME-OK");
