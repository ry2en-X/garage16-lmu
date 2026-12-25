// pages/whats_new.js — V1.1: what a new version brings, in a driver's words (core/whats_new_data.js). Public.
import { el } from "../core/format.js";
import { getLanguage, t } from "../core/i18n.js";
import { WHATS_NEW } from "../core/whats_new_data.js";

export async function renderWhatsNew(container) {
  container.appendChild(el("h1", {}, t("What's new")));
  for (const release of WHATS_NEW) {
    container.appendChild(el("div", { class: "card section" }, [
      el("h2", {}, `Version ${release.version}`),
      el("ul", { class: "whats-new" }, (release.points[getLanguage()] || release.points.en).map((point) => el("li", {}, point))),
    ]));
  }
}
