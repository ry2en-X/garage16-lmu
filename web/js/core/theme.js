// core/theme.js — the light look of the website (V1.0.7; the desktop client has had one since V1.0.6, same colours).
//
// CSS reads its colours from variables (css/styles.css :root and :root[data-theme="light"]). What JavaScript draws —
// charts, maps, small pictures — is written in the dark theme's colours; ink() gives the matching one of the theme
// being shown. The theme never changes while a page is open (js/theme_boot.js), so a colour may be a constant.

import { t } from "./i18n.js";

const KEY = "garage16_theme";
export const THEMES = ["dark", "light", "auto"];

export const isLight = () => typeof document !== "undefined" && document.documentElement.getAttribute("data-theme") === "light";

// dark -> light: the same hue, dark enough to be read on white (at least 3 : 1, text 4.5 : 1; tests/js/v107_theme)
export const LIGHT_OF = Object.freeze({
  "#e0472b": "#c2341b", "#4c9be8": "#1f6fbf", "#4fb3e8": "#1b75ab", "#4ca771": "#22734a", "#d8a83e": "#8a5f00",
  "#b276e0": "#7a3dc2", "#e07ab0": "#b0397a", "#5fc9c2": "#0f7a73", "#c9c25f": "#6f6a00", "#f2994a": "#b05500",
  "#ecedee": "#14171a", "#8b9199": "#59616a", "#5a6068": "#8a929a", "#2c3136": "#cdd2d6", "#33383d": "#c3c9ce",
  "#e5484d": "#c62a30", "#f5a524": "#9a5b00", "#f2d544": "#7d6900", "#1b261d": "#dde6da", "#d9dcdf": "#59616a",
});
// The three colours of the analysis a driver may have saved without ever choosing them, back again
const DARK_OF = Object.freeze({ "#c2341b": "#e0472b", "#1b75ab": "#4fb3e8", "#14171a": "#ecedee" });

export function ink(color) {
  return (isLight() && LIGHT_OF[String(color).toLowerCase()]) || color;
}

// a colour out of the browser's storage: one of the defaults follows the theme, any other is the driver's own wish
export function savedInk(color) {
  const key = String(color).toLowerCase();
  return isLight() ? (["#e0472b", "#4fb3e8", "#ecedee"].includes(key) ? LIGHT_OF[key] : color) : DARK_OF[key] || color;
}

export function themeChoice() {
  try {
    const stored = localStorage.getItem(KEY);
    return THEMES.includes(stored) ? stored : "dark";
  } catch {
    return "dark";
  }
}

const hooks = { reload: () => window.location.reload() };
export const _hooks = hooks;   // tests

// The menu switch under the language: the same kind of control, the current choice marked.
export function createThemeSwitch() {
  const wrap = document.createElement("div");
  wrap.className = "lang-switch theme-switch";
  wrap.setAttribute("role", "group");
  wrap.setAttribute("aria-label", t("Theme"));
  const current = themeChoice();
  const names = { dark: t("Dark"), light: t("Light"), auto: t("Auto") };
  for (const name of THEMES) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `lang-switch__button${name === current ? " active" : ""}`;
    button.dataset.theme = name;
    button.setAttribute("aria-pressed", name === current ? "true" : "false");
    if (name === "auto") button.title = t("Like your device");
    button.textContent = names[name];
    button.addEventListener("click", () => {
      if (name === themeChoice()) return;
      try {
        localStorage.setItem(KEY, name);
      } catch {
        return;                 // nothing can be stored here: a reload would change nothing
      }
      hooks.reload();
    });
    wrap.appendChild(button);
  }
  return wrap;
}
