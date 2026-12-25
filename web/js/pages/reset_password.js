// pages/reset_password.js — the landing page for the link in a
// password-reset email (#/reset-password?token=...). See
// server/api/v1/accounts.py's confirm_password_reset.

import { api, ApiError } from "../core/api.js";
import { el } from "../core/format.js";

import { t } from "../core/i18n.js";
import { concealPasswords, passwordField } from "../core/password_field.js";
export async function renderResetPassword(container, token) {
  container.appendChild(el("h1", {}, t("Reset your password")));

  if (!token) {
    container.appendChild(
      el(
        "div",
        { class: "notice notice--error" },
        t("No reset token found in this link. Request a new one from the Account page.")
      )
    );
    return;
  }

  container.appendChild(
    el("p", { class: "subtitle" }, t("Choose a new password for your Garage16 account."))
  );

  const card = el("div", { class: "card" });
  const pwField = passwordField("newPw", t("New password"), { autocomplete: "new-password" });
  const pwConfirmField = passwordField("newPwConfirm", t("Confirm new password"), { autocomplete: "new-password" });
  const everything = el("input", { id: "resetEverything", type: "checkbox" });
  const everythingRow = el("label", { class: "check-row", for: "resetEverything" }, [everything,
    el("span", {}, t("Somebody else may have had access: also unlink Google, Discord, Steam and the Discord bot, disconnect all PCs and end all AI keys. Only the new password then opens the account; you link and connect again what is yours."))]);
  const submitBtn = el("button", { class: "btn" }, t("Set new password"));
  const out = el("div");

  submitBtn.addEventListener("click", async () => {
    const pw = pwField.querySelector("input").value;
    const pwConfirm = pwConfirmField.querySelector("input").value;
    out.innerHTML = "";
    concealPasswords(card);
    if (pw !== pwConfirm) {
      out.appendChild(el("div", { class: "notice notice--error" }, t("Passwords don't match.")));
      return;
    }
    submitBtn.disabled = true;
    try {
      const all = everything.checked;
      const result = await api.confirmPasswordReset(token, pw, all);
      out.appendChild(
        el(
          "div",
          { class: "notice notice--success" },
          t("Password updated. All browsers were signed out. You can sign in with the new password now.")
        )
      );
      if (result && result.status === "all_access_ended") {
        out.appendChild(el("div", { class: "notice notice--basic" },
          t("The address of this account had never been confirmed. So everything that opened it before was ended: linked sign-in services, the Discord bot, connected PCs and AI keys. The address is confirmed now.")));
      }
      else if (all) out.appendChild(el("div", { class: "notice notice--basic" }, t("Linked sign-in services and the Discord bot were unlinked, all PCs disconnected and all AI keys ended.")));
      const toAccount = el("a", { href: "/account", class: "btn", style: "margin-top:12px;display:inline-block;" }, t("Go to sign in"));
      out.appendChild(toAccount);
    } catch (err) {
      out.appendChild(
        el("div", { class: "notice notice--error" }, err instanceof ApiError ? err.message : t("Something went wrong."))
      );
    } finally {
      submitBtn.disabled = false;
    }
  });

  card.appendChild(pwField);
  card.appendChild(pwConfirmField);
  card.appendChild(everythingRow);
  card.appendChild(submitBtn);
  card.appendChild(out);
  container.appendChild(card);
}
