// core/whats_new_dialog.js — V1.1.1: the window after an update. Loaded by whats_new_gate.js, only when it is due.
import { compareVersions } from "./whats_new_gate.js";
import { el } from "./format.js";
import { getLanguage, t, tp } from "./i18n.js";
import { WHATS_NEW } from "./whats_new_data.js";

const PAGE = "/whats-new";
const EARLIER_SHOWN = 2;      // versions below the newest one that get a sentence; the rest is only counted

/** The versions with an entry after `seen`, up to `site`, newest first. */
export function missedVersions(seen, site, releases = WHATS_NEW) {
  return releases.filter((r) => compareVersions(r.version, seen) > 0 && compareVersions(r.version, site) <= 0);
}

export function openWhatsNew(missed, parent = document.body) {
  const lang = getLanguage();
  const [newest, ...earlier] = missed;
  const before = document.activeElement;

  const ok = el("button", { class: "btn", type: "button" }, t("Got it"));
  const pageLink = (href, attrs, text) => el("a", { href, ...attrs, onclick: () => close(false) }, text);
  const more = earlier.length - EARLIER_SHOWN;
  const box = el("div", { class: "lang-popup news", role: "dialog", "aria-modal": "true", "aria-labelledby": "newsTitle", tabindex: "-1" }, [
    el("h2", { id: "newsTitle" }, t("New in Garage16 {0}", [newest.version])),
    el("ul", { class: "news__points" }, newest.points.filter((p) => p.window).map((p) => el("li", {}, p[lang]))),
    earlier.length ? el("div", { class: "news__earlier" }, [
      el("h3", {}, t("Also new since your last visit")),
      ...earlier.slice(0, EARLIER_SHOWN).map((r) => el("p", {}, [
        pageLink(`${PAGE}#${r.version}`, { class: "news__version" }, t("Version {0}", [r.version])), " ", r.summary[lang],
      ])),
      more > 0 ? el("p", {}, tp("And {0} more update before that.", "And {0} more updates before that.", more)) : null,
    ]) : null,
    el("div", { class: "news__actions" }, [ok, pageLink(PAGE, { class: "news__all" }, t("See all updates"))]),
  ]);
  const overlay = el("div", { class: "lang-overlay", "data-whats-new": "1" }, box);

  function close(giveFocusBack = true) {
    document.removeEventListener("keydown", onKey, true);
    overlay.remove();
    if (giveFocusBack && before && before.isConnected && before.focus) before.focus();
  }
  function onKey(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close();
      return;
    }
    if (event.key !== "Tab") return;
    const stops = [...box.querySelectorAll("a[href], button")];
    const at = stops.indexOf(document.activeElement);
    const next = event.shiftKey ? (at <= 0 ? stops.length - 1 : at - 1) : (at + 1) % stops.length;
    event.preventDefault();
    stops[next].focus();
  }
  ok.addEventListener("click", () => close());
  document.addEventListener("keydown", onKey, true);
  parent.appendChild(overlay);
  box.focus();                 // the title is read first, and a small screen starts at the top
  return overlay;
}
