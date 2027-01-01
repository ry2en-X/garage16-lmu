// pages/admin_accounts.js — V1.2.1.1: admins with their own account (server/api/v1/admin_accounts.py), and the head admin's
// choice of the sample analysis (server/analysis/sample.py).

import { api } from "../core/api.js";
import { ADMIN_SESSION, adminStore } from "../core/admin_store.js";
import { el } from "../core/format.js";
import { t } from "../core/i18n.js";
import { link } from "../core/link.js";
import { reauthPrompt } from "./account_ways.js";

const error = (text) => el("div", { class: "notice notice--error", role: "alert" }, text);

/** The gate for somebody signed in who is an admin; nothing at all for everybody else. */
export async function openWithAccount(box) {
  let who;
  try {
    who = await api.whoami();
  } catch {
    return;
  }
  if (!who.is_admin) return;
  const out = el("div", { "aria-live": "polite" });
  const open = async (password) => {
    try {
      await api.adminOpen(password);
    } catch (err) {
      if (err.code === "reauth_required") {
        const ways = await api.identities().catch(() => null);
        reauthPrompt(out, ways, "/admin", t("Confirm that it is you first, then open the admin area again."), open);
      } else {
        out.replaceChildren(error(err.code === "wrong_password" ? t("The current password is wrong.")
          : err.code === "browser_only" || err.code === "no_sign_in" ? t("Sign in on the website in your browser for this.") : err.message));
      }
      return;
    }
    adminStore.setToken(ADMIN_SESSION);
    window.location.reload();
  };
  box.replaceChildren(el("div", { class: "card", "data-admin-account": "" }, [
    el("h2", {}, t("Open with your account")),
    el("p", { class: "subtitle" }, t("You are an admin, {0}. The admin area stays open in this browser for 8 hours.", [who.display_name])),
    el("button", { type: "button", class: "btn", onclick: () => open() }, t("Open admin area")), out,
  ]));
}

export function adminToggle(token, driver, refresh, out) {
  const button = el("button", { type: "button", class: "btn btn--ghost", "data-admin": String(driver.driver_id) }, driver.is_admin ? t("Admin: yes") : t("Admin: no"));
  button.title = t("An admin decides about reports and waiting laps with his own account, never about his own. Everything else stays with you.");
  button.addEventListener("click", async () => {
    if (!driver.is_admin && !window.confirm(t("Make {0} an admin? This driver can then decide about reports and waiting laps.", [driver.display_name]))) return;
    button.disabled = true;
    try {
      await api.adminAppoint(token, driver.driver_id, !driver.is_admin);
      await refresh();
    } catch (err) {
      out.prepend(error(err.code === "no_sign_in" ? t("This driver cannot sign in on the website, or the account is locked.") : err.message));
      button.disabled = false;
    }
  });
  return button;
}

/** "/analysis/12/vs/34" or the whole address of a comparison -> [12, 34], else null */
export function lapsOfAddress(text) {
  const found = /\/analysis\/(\d+)\/vs\/(\d+)/.exec(text || "");
  return found ? [Number(found[1]), Number(found[2])] : null;
}

const WHY = () => ({
  "Two different laps are needed.": t("Two different laps are needed."),
  "Both laps have to count.": t("Both laps have to count."),
  "Both laps have to be from the same driver.": t("Both laps have to be from the same driver."),
  "Both laps have to be from the same track.": t("Both laps have to be from the same track."),
});

export async function sampleCard(token) {
  const now = el("div");
  const out = el("div", { "aria-live": "polite" });
  const address = el("input", { id: "sampleAddress", type: "text", placeholder: "/analysis/12/vs/34" });
  const show = (laps) => now.replaceChildren(laps.length
    ? el("p", {}, [el("a", { href: link.analysis({ a: laps[0], b: laps[1] }) }, t("Visitors see this comparison")), " ",
      el("button", { type: "button", class: "btn btn--ghost btn--sm", "data-sample-off": "", onclick: () => save([]) }, t("Switch off"))])
    : el("p", { class: "subtitle" }, t("No sample: visitors are asked to sign in.")));
  const save = async (laps) => {
    out.replaceChildren();
    try {
      show((await api.adminSetSample(token, laps)).laps);
    } catch (err) {
      out.replaceChildren(error(WHY()[err.message] || err.message));
    }
  };
  const card = el("div", { class: "card", "data-sample": "" }, [
    el("h2", {}, t("Sample analysis for visitors")),
    el("p", { class: "subtitle" }, t("Two laps of one driver that everybody can open without an account, with the driver's name. Take your own, or laps whose driver agreed.")),
    now,
    el("div", { class: "inline-form" }, [
      el("div", { class: "field" }, [el("label", { for: "sampleAddress" }, t("Address of a comparison")), address]),
      el("button", { type: "button", class: "btn", "data-sample-save": "", onclick: () => {
        const laps = lapsOfAddress(address.value);
        if (laps) save(laps);
        else out.replaceChildren(error(t("Compare two laps in the LapTime Analyzer and paste the address of that page here.")));
      } }, t("Save")),
    ]), out,
  ]);
  try {
    show((await api.adminSample(token)).laps);
  } catch (err) {
    now.replaceChildren(error(err.message));
  }
  return card;
}
