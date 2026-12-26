// pages/verify_email.js — the landing page for the link in a
// verification email (#/verify-email?token=...). See
// server/api/v1/accounts.py's confirm_email_verification.

import { api, ApiError } from "../core/api.js";
import { el } from "../core/format.js";

import { t } from "../core/i18n.js";
export async function renderVerifyEmail(container, token) {
  container.appendChild(el("h1", {}, t("Verify your email")));

  if (!token) {
    container.appendChild(
      el("div", { class: "notice notice--error" }, t("No verification token found in this link."))
    );
    return;
  }

  // V1.1.2: opening the link confirms nothing yet. Somebody else may have signed up with this address
  const card = el("div", { class: "card" });
  const button = el("button", { class: "btn", type: "button" }, t("Confirm email"));
  card.append(el("p", {}, t("Only confirm if you made this Garage16 account yourself.")), button);
  container.appendChild(card);
  button.addEventListener("click", () => confirm(card, button, token));
}

async function confirm(card, button, token) {
  button.disabled = true;
  try {
    await api.confirmEmailVerification(token);
    card.replaceChildren();
    card.appendChild(el("div", { class: "notice notice--success" }, t("Email verified. Thanks!")));
    card.appendChild(
      el("a", { href: "/account", class: "btn", style: "margin-top:12px;display:inline-block;" }, t("Go to Account"))
    );
  } catch (err) {
    card.replaceChildren(
      el("div", { class: "notice notice--error" }, err instanceof ApiError ? err.message : t("Something went wrong."))
    );
  }
}
