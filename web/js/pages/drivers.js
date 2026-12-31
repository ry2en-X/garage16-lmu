// pages/drivers.js — V1.0.9: "Drivers" in the menu under Racing: who drove last, and all hits of a search.
// Signed-in drivers only. /drivers?q=name keeps the search in the address.

import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { el } from "../core/format.js";
import { loadError } from "../core/load_error.js";
import { t } from "../core/i18n.js";
import { link } from "../core/link.js";
import { loadTrackNames } from "../core/tracks.js";
import { routeQuery, setAddress } from "../core/router.js";
import { driverDetail, liveSearch, MIN_LETTERS } from "../core/driver_search.js";
import { renderSignInPrompt } from "./auth.js";

export const PAGE_SIZE = 25;

function row(hit) {
  const detail = driverDetail(hit);
  return el("a", { class: "driver-row", href: link.driver(hit.driver_id, hit.display_name) }, [
    el("strong", { class: "driver-row__name" }, hit.display_name),
    detail ? el("span", { class: "driver-row__detail" }, detail) : null,
  ]);
}

export async function renderDrivers(container) {
  if (!store.isSignedIn()) {
    renderSignInPrompt(container, t("Sign in to find drivers."));
    return;
  }
  const input = el("input", { id: "driversQuery", type: "search", autocomplete: "off", maxlength: "60", placeholder: t("Name of a driver"), value: routeQuery().get("q") || "" });
  const heading = el("h2", {});
  const list = el("div", { class: "card driver-list" });
  const footer = el("div", { class: "picker__more" });
  container.appendChild(el("h1", {}, t("Drivers")));
  container.appendChild(el("p", { class: "subtitle" }, t("Drivers with at least one official lap. Anyone else only by the exact name.")));
  container.appendChild(el("div", { class: "inline-form section" }, [
    el("div", { class: "field" }, [el("label", { for: "driversQuery" }, t("Find a driver")), input]),
  ]));
  container.appendChild(heading);
  container.appendChild(list);
  container.appendChild(footer);

  await loadTrackNames();

  // one block of hits; offset 0 starts the list again
  async function load(q, offset, isCurrent) {
    let answer;
    try {
      answer = await api.searchDrivers(q, { limit: PAGE_SIZE, offset });
    } catch (err) {
      if (isCurrent()) footer.replaceChildren(loadError(err));
      return;
    }
    if (!isCurrent()) return;
    heading.textContent = q ? t("Search results") : t("Recently active");
    if (!offset) list.replaceChildren();
    list.append(...answer.results.map(row));
    if (!list.children.length) list.appendChild(el("div", { class: "empty-state" }, q ? t("No driver found.") : t("No drivers with an official lap yet.")));
    footer.replaceChildren();
    if (answer.has_more) {
      const more = el("button", { type: "button", class: "btn btn--ghost", "data-more": "drivers" }, t("Load more"));
      more.addEventListener("click", () => {
        more.disabled = true;
        load(q, offset + answer.results.length, isCurrent);
      });
      footer.appendChild(more);
    }
  }

  const live = liveSearch(input, (text, isCurrent) => {
    // one letter: not a search yet, the list of the last drivers stays
    const q = text.length >= MIN_LETTERS ? text : "";
    setAddress(link.page("drivers", { q }), container);
    return load(q, 0, isCurrent);
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") live.now();
  });
  await live.now();
}
