// core/load_error.js — V1.2.1: what a page shows when its data did not come: what happened, and a button to try again.
import { el } from "./format.js";
import { t } from "./i18n.js";

export function loadError(err) {
  const again = el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: () => window.location.reload() }, t("Try again"));
  return el("div", { class: "notice notice--error", role: "alert" }, [
    el("p", {}, (err && err.message) || t("Something went wrong rendering this page.")), again]);
}
