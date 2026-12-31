// core/load_error.js — V1.2.1: what a page shows when its data did not come: what happened, and a button to try again.
import { el } from "./format.js";
import { t } from "./i18n.js";

// The browser's own words ("Failed to fetch dynamically imported module: …") are English and for whoever builds the page.
function words(err) {
  if (!err || !["TypeError", "ReferenceError", "SyntaxError", "RangeError"].includes(err.name)) return (err && err.message) || t("Something went wrong rendering this page.");
  console.error(err);
  return /module/i.test(err.message) ? t("This page could not be loaded. Please check your connection and try again.") : t("Something went wrong rendering this page.");
}

// `retry`: asks for the same data once more; without it the whole page is loaded again.
export function loadError(err, retry = () => window.location.reload()) {
  const again = el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: () => retry() }, t("Try again"));
  return el("div", { class: "notice notice--error", role: "alert" }, [el("p", {}, words(err)), again]);
}
