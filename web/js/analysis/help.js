// analysis/help.js — V1.0.5: explanatory text behind a "?" instead of standing on the page.
//
// A small round button; a tap or click (or Enter / Space) shows or hides the text right under it —
// no hover needed, so it works on a phone. The text is in the DOM all the time (hidden), so
// screen readers and "find in page" still reach it via aria-expanded / aria-controls.

import { el } from "../core/format.js";
import { t } from "../core/i18n.js";

let counter = 0;

export function helpNote(text, { className = "" } = {}) {
  counter += 1;
  const id = `help-note-${counter}`;
  const body = el("div", { class: "help-note__text subtitle", id, hidden: "" }, text);
  const button = el("button", {
    type: "button", class: "help-note__btn", "aria-expanded": "false", "aria-controls": id,
    "aria-label": t("Explanation"), title: t("Explanation"),
  }, "?");
  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) body.removeAttribute("hidden");
    else body.setAttribute("hidden", "");
  });
  return el("div", { class: `help-note ${className}`.trim() }, [button, body]);
}
