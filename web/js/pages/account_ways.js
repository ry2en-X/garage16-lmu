// pages/account_ways.js — V1.1 C2: Account -> Security, the ways to sign in: email and password, Google, Discord,
// Steam. Link, unlink, and "confirm that it is you" at a service for accounts without a password. A server without
// any service set up shows nothing here.

import { api } from "../core/api.js";
import { el } from "../core/format.js";
import { store } from "../core/state.js";
import { locale, t } from "../core/i18n.js";
import { inDesktopApp } from "../core/app_bridge.js";
import { hooks, problemText, providerName } from "../core/sign_in.js";
import { concealPasswords, passwordField } from "../core/password_field.js";

const notice = (kind, message) => el("div", { class: `notice notice--${kind}` }, message);
const day = (iso) => (iso ? new Date(iso).toLocaleDateString(locale()) : "—");

// only an address of a web page, as the server gives it for a service
function leaveFor(url) {
  if (!/^https?:\/\//.test(url || "")) throw new Error(t("The sign-in did not work. Please start again."));
  hooks.go(url);
}

/** "Confirm with …" for each linked service that can be used here; `returnTo` is where the service sends back. */
function reauthButtons(state, returnTo, out) {
  const usable = (state.linked || []).filter((i) => i.available && !(i.provider === "google" && inDesktopApp()));
  return el("div", { class: "account-actions" }, usable.map((i) => {
    const button = el("button", { class: "btn btn--ghost", type: "button", "data-reauth": i.provider }, t("Confirm with {0}", [providerName(i.provider)]));
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        leaveFor((await api.reauthProvider(i.provider, returnTo)).url);
      } catch (err) {
        out.replaceChildren(notice("error", problemText(err, i.provider)));
        button.disabled = false;
      }
    });
    return button;
  }));
}

/** For an account without a password before a protected action: puts `text` and the buttons into `box`. */
// V1.1.2: `retry(password)` does the step again with the password typed in here, for an account that has one
export function reauthPrompt(box, state, returnTo, text, retry) {
  const out = el("div", { "aria-live": "polite" });
  if (retry && (!state || state.has_password)) {
    const field = passwordField("proofPassword", t("Current password"), { autocomplete: "current-password" });
    const send = () => {
      const password = field.querySelector("input").value;
      if (password) retry(password);
    };
    box.replaceChildren(el("form", { class: "reauth-prompt", novalidate: "novalidate", onSubmit: (e) => { e.preventDefault(); send(); } }, [
      notice("basic", t("Enter your current password to confirm that it is you.")), field,
      el("button", { class: "btn", type: "submit" }, t("Confirm")), out]));
    field.querySelector("input").focus();
    return;
  }
  const buttons = reauthButtons(state || {}, returnTo, out);
  // no service that can be used here: a fresh sign-in counts just the same
  if (!buttons.childElementCount) buttons.appendChild(el("p", { class: "account-hint" }, t("Sign out, sign in again and then try it once more.")));
  box.replaceChildren(el("div", { class: "reauth-prompt" }, [notice("basic", text), buttons, out]));
}

const BACK = "/account?auth=proven#accountSecurity";

export function createWaysCard({ onPasswordJump }) {
  const card = el("div", { class: "card", id: "waysCard", hidden: "hidden" });
  const ways = { card, state: null };

  ways.load = async () => {
    // the server changes these only from a browser's own sign-in, not with a pasted auth token
    if (!store.getSession()?.viaCookie) return;
    let state;
    try {
      state = await api.identities();
    } catch (err) {
      if (err.status === 404) return;      // a server before 1.1
      card.hidden = false;
      card.replaceChildren(el("h3", {}, t("Sign-in methods")), notice("error", err.message));
      return;
    }
    ways.state = state;
    card.hidden = !(state.linked || []).length && !(state.can_link || []).length;
    if (card.hidden) return;
    draw(state);
    if (ways.onShown) ways.onShown();
  };

  function draw(state) {
    const out = el("div", { "aria-live": "polite" });
    const needsPassword = state.has_password && !state.proven;
    const passwordBox = needsPassword
      ? passwordField("wayPassword", t("Current password (needed to link or unlink)"), { autocomplete: "current-password" }) : null;

    // runs a change with the password if one is needed
    const act = async (button, provider, run) => {
      out.replaceChildren();
      const password = passwordBox ? passwordBox.querySelector("input").value : "";
      if (passwordBox) concealPasswords(passwordBox);
      if (needsPassword && !password) {
        out.replaceChildren(notice("error", t("Enter your current password first.")));
        passwordBox.querySelector("input").focus();
        return;
      }
      button.disabled = true;
      try {
        await run(password || undefined);
      } catch (err) {
        if (err.code === "reauth_required") {
          out.replaceChildren(notice("error", problemText(err, provider)), reauthButtons(state, BACK, out));
        } else {
          out.replaceChildren(notice("error", problemText(err, provider)));
        }
        button.disabled = false;
      }
    };

    const row = (title, meta, tag, button) => el("div", { class: "card-row" }, [
      el("div", {}, [el("strong", {}, title), meta ? el("div", { class: "account-meta" }, meta) : null]),
      el("div", { class: "way__side" }, [tag, button]),
    ]);
    const tag = (kind, text) => el("span", { class: kind ? `tag tag--${kind}` : "tag" }, text);

    let setPassword = null;
    if (!state.has_password) {
      setPassword = el("button", { class: "btn btn--ghost btn--sm", type: "button" }, t("Set a password"));
      setPassword.addEventListener("click", () => onPasswordJump());
    }
    const rows = [row(t("Email and password"), null, state.has_password ? tag("valid", t("set")) : tag("", t("not set")), setPassword)];

    for (const i of state.linked) {
      const name = providerName(i.provider);
      const button = el("button", { class: "btn btn--ghost btn--sm", type: "button", "data-unlink": i.provider,
        ...(i.can_unlink ? {} : { disabled: "disabled" }) }, t("Unlink"));
      button.addEventListener("click", () => {
        if (!window.confirm(t("Unlink {0}? Every other browser is signed out.", [name]))) return;
        act(button, i.provider, async (password) => {
          await api.unlinkProvider(i.provider, password);
          await ways.load();
          card.appendChild(notice("success", t("{0} is no longer linked.", [name])));
        });
      });
      const meta = [t("Linked {0} · last used {1}", [day(i.linked_at), day(i.last_used_at)]),
        i.available ? null : t("Switched off on this server."),
        i.can_unlink ? null : t("This is your last way to sign in. Set a password or link another service first.")].filter(Boolean).join(" ");
      rows.push(row(name, meta, tag("valid", t("linked")), button));
    }
    for (const p of state.can_link) {
      const name = providerName(p.id);
      if (p.id === "google" && inDesktopApp()) {
        rows.push(row(name, t("Google does not allow signing in inside this window. Use garage16 in your normal browser for that."), tag("", t("not linked")), null));
        continue;
      }
      const button = el("button", { class: "btn btn--ghost btn--sm", type: "button", "data-link": p.id }, t("Link"));
      button.addEventListener("click", () => act(button, p.id, async (password) => leaveFor((await api.linkProvider(p.id, password)).url)));
      rows.push(row(name, null, tag("", t("not linked")), button));
    }

    const proof = !state.has_password && !state.proven && state.linked.length
      ? [el("p", { class: "account-hint" }, t("Before you link or unlink something, confirm that it is you.")), reauthButtons(state, BACK, out)]
      : [];
    card.replaceChildren(el("h3", {}, t("Sign-in methods")),
      el("p", { class: "subtitle" }, t("How you get into this account. Signing in with Discord and the Discord bot (under Connections) are two separate things.")),
      ...rows, ...[passwordBox].filter(Boolean), ...proof, out);
  }
  return ways;
}
