// core/whats_new_gate.js — V1.1.1: decides whether the window "New in Garage16 …" is due. Small on purpose: every page
// loads it, the texts and the window itself (whats_new_dialog.js, whats_new_data.js) only when somebody has missed
// a version.
//
// The version seen last is kept in this browser. Shown once per version: it is noted BEFORE the window opens, so
// leaving by a link, Esc or closing the tab all count. If nothing can be stored, the window never shows (it would
// come back on every page). A first visit gets no window; the version is only noted.

import { store } from "./state.js";
import { termsSettled } from "./terms_gate.js";

const SEEN_KEY = "garage16_seen_version";
// Who used Garage16 before V1.1.1 has no version stored: V1.1.0 ran only for hours, so it counts as missed too.
const BEFORE_THIS_FEATURE = "1.0.9";
// Signing in, legal texts, confirmations (/account#connect), admin: never interrupted. The window comes on the next page.
const QUIET_PAGES = new Set(["account", "admin", "reset-password", "verify-email", "imprint", "privacy", "terms", "licenses"]);

let seen = null;       // the version seen last while a window may be due, else null
let site = null;       // the version of the website
let loading = false;
let pageShown = () => null;   // the route being shown (core/router.js currentRoute)

/** < 0, 0, > 0 like a - b ("1.0.10" is newer than "1.0.9", "1.0.3.1" newer than "1.0.3"). */
export function compareVersions(a, b) {
  const [x, y] = [a, b].map((v) => String(v).split(".").map(Number));
  for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
    const diff = (x[i] || 0) - (y[i] || 0);
    if (diff) return diff;
  }
  return 0;
}

const isVersion = (text) => /^\d+(\.\d+)+$/.test(text || "") || /^\d+$/.test(text || "");

function siteVersion() {
  const meta = document.querySelector('meta[name="garage16-version"]');
  const version = meta ? (meta.getAttribute("content") || "").trim() : "";
  return isVersion(version) ? version : null;
}

// Throws when the storage is blocked. Reads back: some browsers accept a write and forget it.
function remember(version) {
  localStorage.setItem(SEEN_KEY, version);
  if (localStorage.getItem(SEEN_KEY) !== version) throw new Error("not stored");
}

// Something Garage16 keeps in this browser: a session, a language, a theme, an analysis layout …
function usedBefore() {
  for (let i = 0; i < localStorage.length; i += 1) {
    const key = localStorage.key(i);
    if (key !== SEEN_KEY && /^(garage16|lmu_garage)_/.test(key)) return true;
  }
  return false;
}

/** Once, when the website starts and before it stores anything itself. */
export function startWhatsNew(currentRoute) {
  pageShown = currentRoute;
  seen = null;
  site = siteVersion();
  if (!site) return;
  try {
    const stored = localStorage.getItem(SEEN_KEY);
    if (stored === null && !usedBefore()) {
      remember(site);
      return;
    }
    const last = isVersion(stored) ? stored : BEFORE_THIS_FEATURE;
    if (compareVersions(site, last) > 0) seen = last;
  } catch {
    seen = null;         // the storage is blocked: no window at all
  }
}

// The PC app's analysis window: pywebview's object may arrive after the first page, WebView2's is there from the start.
const inAppWindow = () => !!(window.pywebview || (window.chrome && window.chrome.webview));

function mayShow() {
  const route = pageShown();
  return !!route && !QUIET_PAGES.has(route.name)
    && !(route.auth && !store.isSignedIn())       // such a page shows the sign-in form
    && !inAppWindow()
    && termsSettled()
    && !document.querySelector('[aria-modal="true"], [data-language-hint]');
}

/** After a page is drawn, and after the terms or the language were settled. */
export async function showWhatsNewIfDue() {
  if (seen === null || loading) return;
  const route = pageShown();
  if (route && route.name === "whats-new") {      // the page says it all
    try {
      remember(site);
    } catch { /* then there will be no window either */ }
    seen = null;
    return;
  }
  if (!mayShow()) return;
  loading = true;
  try {
    const { missedVersions, openWhatsNew } = await import("./whats_new_dialog.js");
    const missed = missedVersions(seen, site);
    if (missed.length && !mayShow()) return;       // another page or window came meanwhile: next time
    const elsewhere = localStorage.getItem(SEEN_KEY);            // another tab was faster
    remember(site);
    seen = null;
    if (missed.length && !(isVersion(elsewhere) && compareVersions(elsewhere, site) >= 0)) openWhatsNew(missed);
  } catch {
    seen = null;         // not loaded or not stored: never in the way
  } finally {
    loading = false;
  }
}
