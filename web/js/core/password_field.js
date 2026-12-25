// password_field.js — V1.1 C1: the one password box of the website. Hidden by default, a real button shows it, every
// form hides it again when it is sent (concealPasswords). Nothing is stored. The input keeps the id and autocomplete
// it was given, so password managers see the same fields as before.

import { el } from "./format.js";
import { t } from "./i18n.js";

function set(input, button, shown) {
  input.type = shown ? "text" : "password";
  button.setAttribute("aria-pressed", shown ? "true" : "false");
}

/** A .field with the label, the input and the button. `attrs` go to the input; `reveal` is the button's full name
 * for screen readers where the box is not a password ("Show token"). */
export function passwordField(id, label, attrs = {}, { reveal } = {}) {
  // no spelling check or auto-correction while the text is visible: some of them send it away
  const input = el("input", { id, type: "password", spellcheck: "false", autocapitalize: "off", autocorrect: "off", ...attrs });
  const button = el("button", { class: "pw-toggle", type: "button", "aria-pressed": "false",
    "aria-controls": id, "aria-label": reveal || t("Show password") }, t("Show"));
  button.addEventListener("click", () => set(input, button, input.type === "password"));
  return el("div", { class: "field" }, [el("label", { for: id }, label), el("div", { class: "pw-row" }, [input, button])]);
}

export function concealPasswords(root) {
  root.querySelectorAll(".pw-row").forEach((row) => set(row.querySelector("input"), row.querySelector("button"), false));
}
