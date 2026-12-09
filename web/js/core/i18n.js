// i18n.js — English and German for the whole web app.
//
// How it works, on purpose the simplest thing that stays checkable:
//   * The ENGLISH text in the code is the key: t("Choose Lap 1"). With English selected t()
//     returns it unchanged, so the code reads as before and everything that looks for
//     English text (tests, docs) keeps working.
//   * With German selected t() looks the same string up in i18n/de.js; a string without a
//     German entry is shown in English (never a key, never blank). tests/web/test_i18n.py fails
//     if any t("...") in the code has no German entry or an entry is no longer used, so
//     "forgot to translate" cannot ship silently.
//   * Variables: t("Welcome back, {0}.", [name]). Plurals: tp("{0} lap", "{0} laps", n).
//   * V1.0.4: the first visit starts in the browser's language (German browsers get German) — no
//     dialog in front of the page any more (it covered every page opened from a Discord link, even
//     the 404). A small bar at the bottom offers the other language once; the EN | DE switch in
//     the menu works at any time. The choice is kept in this browser (localStorage). Switching
//     reloads the page: the pages build their DOM from text once, so a reload is the one way no
//     stale English is left.
//   * Not translated, deliberately: text that comes from the SERVER (error messages in the
//     server's `detail`), driver / track / car names, lap times (m:ss.mmm in both languages),
//     and the channel names, units and groups the server defines for the analysis.
//
//   * V1.0.5: i18n/de.js (122 KB, 42 KB gzip) is loaded only when German is selected: English
//     visitors never fetch it. main.js awaits initLanguage() BEFORE the router (and with it every
//     module that calls t()) is loaded, so German pages never flash English text; tests do the
//     same (`await initLanguage()`) after choosing German.
//
// Works in plain Node too (tests): no window or storage is needed, English is the default.

// The German texts: empty until initLanguage() has loaded i18n/de.js (German only).
let DE = {};
let germanLoading = null;

export const STORAGE_KEY = "garage16_language";
export const LANGUAGES = [["en", "English"], ["de", "Deutsch"]];
const CODES = LANGUAGES.map(([code]) => code);

// Tests replace this (jsdom cannot reload a page).
export const hooks = { reload: () => window.location.reload() };

function readStored() {
  try {
    const value = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
    return CODES.includes(value) ? value : null;
  } catch {
    return null;
  }
}

// The language a first-time visitor probably wants: German browsers get German.
export function suggestedLanguage() {
  const preferred = typeof navigator !== "undefined" ? [navigator.language, ...(navigator.languages || [])] : [];
  return preferred.some((l) => typeof l === "string" && l.toLowerCase().startsWith("de")) ? "de" : "en";
}

let language = readStored() || suggestedLanguage();

// Loads the German texts when German is selected (nothing to do for English). Safe to call many
// times; if the file cannot be loaded the pages simply stay English (the lookup falls back to the key).
export function initLanguage() {
  if (language !== "de") return Promise.resolve();
  if (!germanLoading) {
    germanLoading = import("./i18n/de.js").then((module) => { DE = module.DE; }).catch(() => { germanLoading = null; });
  }
  return germanLoading;
}

export const getLanguage = () => language;
export const hasChosenLanguage = () => readStored() !== null;
export const locale = () => (language === "de" ? "de-DE" : "en-GB");

export function setLanguage(next) {
  if (!CODES.includes(next)) return false;
  language = next;
  initLanguage();   // German: start loading the texts (switching reloads the page anyway)
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(STORAGE_KEY, next);
  } catch {
    // no storage: the choice holds until the page is closed
  }
  if (typeof document !== "undefined") document.documentElement.lang = next;
  return true;
}

function fill(text, params) {
  if (params === undefined || params === null) return text;
  return text.replace(/\{(\w+)\}/g, (match, name) => {
    const value = Array.isArray(params) ? params[Number(name)] : params[name];
    return value === undefined || value === null ? match : String(value);
  });
}

const has = (table, key) => Object.prototype.hasOwnProperty.call(table, key);

// t("English text") / t("Hello {0}", [name]) / t("Hello {who}", { who: name })
export function t(text, params) {
  const translated = language === "de" && has(DE, text) ? DE[text] : text;
  return fill(translated, params);
}

// tp("{0} lap", "{0} laps", n) — English and German both use "one" for exactly 1.
export function tp(one, other, n, params = [n]) {
  return t(n === 1 ? one : other, params);
}

// Static markup (index.html): data-i18n="Text" and data-i18n-aria-label="Text".
export function applyStaticTranslations(root = document) {
  root.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.getAttribute("data-i18n"));
  });
  root.querySelectorAll("[data-i18n-aria-label]").forEach((node) => {
    node.setAttribute("aria-label", t(node.getAttribute("data-i18n-aria-label")));
  });
  if (typeof document !== "undefined") document.documentElement.lang = language;
}

function choose(next) {
  setLanguage(next);
  hooks.reload();
}

// The menu switch: "EN | DE", the current one marked. Returns the element.
export function createLanguageSwitch() {
  const wrap = document.createElement("div");
  wrap.className = "lang-switch";
  wrap.setAttribute("role", "group");
  wrap.setAttribute("aria-label", t("Language"));
  for (const [code, name] of LANGUAGES) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `lang-switch__button${code === language ? " active" : ""}`;
    button.setAttribute("data-lang", code);
    button.setAttribute("lang", code);
    button.setAttribute("aria-pressed", code === language ? "true" : "false");
    button.setAttribute("title", name);
    button.textContent = code.toUpperCase();
    button.addEventListener("click", () => {
      if (code !== language) choose(code);
    });
    wrap.appendChild(button);
  }
  return wrap;
}

// V1.0.4 first visit: the page is already in the browser's language; a small bar at the bottom
// (not a dialog — nothing is covered, nothing has to be clicked) offers both languages once, in
// both languages. Choosing one, or closing the bar, stores the choice; it does not come back.
export function showLanguageHint(parent = document.body) {
  const bar = document.createElement("div");
  bar.className = "lang-hint";
  bar.setAttribute("data-language-hint", "1");
  bar.setAttribute("role", "region");
  bar.setAttribute("aria-label", "Language · Sprache");
  const label = document.createElement("span");
  label.className = "lang-hint__label";
  label.textContent = "Language · Sprache";
  bar.appendChild(label);
  for (const [code, name] of LANGUAGES) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `btn btn--sm${code === language ? "" : " btn--ghost"}`;
    button.setAttribute("data-lang", code);
    button.setAttribute("lang", code);
    button.setAttribute("aria-pressed", code === language ? "true" : "false");
    button.textContent = name;
    button.addEventListener("click", () => {
      bar.remove();
      if (code === language) setLanguage(code);
      else choose(code);
    });
    bar.appendChild(button);
  }
  const close = document.createElement("button");
  close.type = "button";
  close.className = "lang-hint__close";
  close.setAttribute("aria-label", "Close · Schließen");
  close.textContent = "×";
  close.addEventListener("click", () => {
    bar.remove();
    setLanguage(language);
  });
  bar.appendChild(close);
  parent.appendChild(bar);
  return bar;
}

export function ensureLanguageChosen(parent) {
  if (hasChosenLanguage()) return null;
  return showLanguageHint(parent);
}
