// pages/account_signin.js — V1.1 C2: what waits for a decision on /account. An unfinished sign-in with Google, Discord
// or Steam (finish the new account, or link it to the account that exists), and the desktop client that asks to be
// connected. Nothing here happens without a click.

import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { el } from "../core/format.js";
import { t } from "../core/i18n.js";
import { navigate } from "../core/router.js";
import { errorText, forgetAsked, keepAskedFrom, problemText, providerName, clientAsks } from "../core/sign_in.js";
import { concealPasswords, passwordField } from "../core/password_field.js";

const notice = (kind, message) => el("div", { class: `notice notice--${kind}` }, message);
const output = () => el("div", { "aria-live": "polite" });

// "I accept the {0} and have read the {1}." -> text with the two links in place (the word order
// differs between the languages, so the sentence is translated whole)
export function withLinks(sentence, links) {
  return sentence.split(/(\{\d+\})/).filter(Boolean).map((part) => {
    const m = /^\{(\d+)\}$/.exec(part);
    return m && links[Number(m[1])] ? links[Number(m[1])] : part;
  });
}

/** The browser is signed in now (finished or linked): on to the next page. */
export function signedIn(result, provider) {
  store.setSession({ driverId: result.driver_id, displayName: result.display_name, viaCookie: true });
  if (clientAsks()) return navigate("/account", { replace: true });
  if (result.linked) return navigate(`/account?auth=linked&provider=${provider}`, { replace: true });
  return navigate(result.created ? "/setup?welcome=1" : "/dashboard", { replace: true });
}

function field(id, label, attrs) {
  return el("div", { class: "field" }, [el("label", { for: id }, label), el("input", { id, ...attrs })]);
}

function checkRow(id, children) {
  return el("label", { class: "check-row", for: id }, [el("input", { id, type: "checkbox" }), el("span", {}, children)]);
}

// a form whose submit button does `send`; the message of a failure appears under it
function form(fields, label, out, provider, send, onProblem) {
  const button = el("button", { class: "btn", type: "submit" }, label);
  const node = el("form", { novalidate: "novalidate" }, [...fields, button]);
  node.addEventListener("submit", async (event) => {
    event.preventDefault();
    concealPasswords(node);
    out.replaceChildren();
    button.disabled = true;
    try {
      await send();
    } catch (err) {
      if (!(onProblem && await onProblem(err))) out.replaceChildren(notice("error", problemText(err, provider)));
    } finally {
      button.disabled = false;
    }
  });
  return node;
}

/**
 * The unfinished sign-in, drawn into `box`. `onStage(stage)` says what it shows: "signup", "code",
 * "existing_account" or "gone" (expired or left).
 */
export async function renderPending(box, { onStage = () => {}, message = null } = {}) {
  let pending;
  try {
    pending = await api.authPending();
  } catch (err) {
    box.replaceChildren(notice("error", problemText(err)));
    onStage("gone");
    return;
  }
  keepAskedFrom(pending.return_to);
  const provider = pending.provider;
  const name = providerName(provider);
  const card = el("div", { class: "card pending-card" });
  const out = output();
  const again = (text) => renderPending(box, { onStage, message: text });
  // the sign-in itself ran out or changed: show what is true now
  const changed = async (err) => {
    if (!["no_pending", "existing_account", "name_taken"].includes(err.code)) return false;
    await again(err.code === "existing_account" ? null : errorText(err.code, provider));
    return true;
  };

  const cancel = el("button", { class: "btn btn--ghost", type: "button" }, t("Cancel"));
  cancel.addEventListener("click", async () => {
    cancel.disabled = true;
    try {
      await api.authPendingLeave();
    } catch { /* it expires by itself */ }
    box.replaceChildren();
    window.history.replaceState(null, "", window.location.pathname);
    onStage("gone");
  });

  const codeForm = (hint) => {
    const codeField = field("pendingCode", t("Code from the email"), { type: "text", maxlength: "32", autocomplete: "one-time-code" });
    return [el("p", { class: "subtitle" }, hint), form([codeField], t("Confirm code"), out, provider, async () => {
      const code = codeField.querySelector("input").value.trim();
      if (!code) return out.replaceChildren(notice("error", t("Please enter the code.")));
      return signedIn(await api.authPendingCode(code), provider);
    }, changed)];
  };

  const signupForm = async () => {
    let legal = {};
    try {
      legal = await api.legal();
    } catch { /* the server says what is missing */ }
    const nameField = field("pendingName", t("Driver name (shown in the leaderboards)"), { type: "text", maxlength: "60", autocomplete: "nickname" });
    nameField.querySelector("input").value = pending.display_name || "";
    const emailField = pending.email_needed ? field("pendingEmail", t("Email"), { type: "email", maxlength: "254", autocomplete: "email" }) : null;
    if (emailField) emailField.querySelector("input").value = pending.email || "";
    const secretField = legal.registration === "secret"
      ? passwordField("pendingSecret", t("Registration secret"), { placeholder: t("from whoever runs this server") }, { reveal: t("Show the registration secret") }) : null;
    const age = checkRow("pendingAge", t("I am at least {0} years old.", [legal.min_age || 16]));
    const terms = checkRow("pendingTerms", withLinks(t("I accept the {0} and have read the {1}."), [
      el("a", { href: "/terms", target: "_blank", rel: "noopener" }, t("terms of use")),
      el("a", { href: "/datenschutz", target: "_blank", rel: "noopener" }, t("privacy policy")),
    ]));
    const hint = emailField
      ? el("p", { class: "subtitle" }, t("We send a code to this address. The account exists once you have entered it.")) : null;
    const known = !emailField && pending.email ? el("p", { class: "subtitle" }, t("Email: {0}, confirmed by {1}.", [pending.email, name])) : null;
    const value = (f) => f.querySelector("input").value.trim();
    const problem = (msg) => out.replaceChildren(notice("error", msg));
    if (legal.registration === "closed") return el("div", { class: "notice notice--error" }, t("Registration is closed on this server."));
    return form([nameField, known, emailField, hint, secretField, age, terms].filter(Boolean),
      emailField ? t("Send code") : t("Create account"), out, provider, async () => {
        if (!value(nameField)) return problem(t("Please enter a driver name."));
        if (emailField && !value(emailField).includes("@")) return problem(t("Please enter your email address."));
        if (!age.querySelector("input").checked) return problem(t("Please confirm your age."));
        if (!terms.querySelector("input").checked) return problem(t("Please accept the terms of use and the privacy policy."));
        const result = await api.authPendingSignup({ displayName: value(nameField), email: emailField ? value(emailField) : null,
          acceptTerms: true, confirmMinAge: true, registrationSecret: secretField ? value(secretField) || undefined : undefined });
        if (result.status === "signed_in") return signedIn(result, provider);
        return again(null);
      }, async (err) => {
        if (err.status === 409 && !err.code) return problem(errorText("name_taken", provider)) || true;
        return changed(err);
      });
  };

  if (message) card.appendChild(notice("error", message));
  if (pending.stage === "existing_account") {
    card.appendChild(el("h2", {}, t("There is already a Garage16 account")));
    card.appendChild(el("p", { class: "subtitle" },
      t("Nothing is linked yet. So that nobody can take over an account, show that it is yours first; then {0} is linked to it.", [name])));
    if (store.isSignedIn()) {
      const link = el("button", { class: "btn", type: "button" }, t("Link {0} to the account you are signed in to", [name]));
      link.addEventListener("click", async () => {
        link.disabled = true;
        out.replaceChildren();
        try {
          await signedIn(await api.authPendingLink(), provider);
        } catch (err) {
          if (!(await changed(err))) {
            out.replaceChildren(notice("error", err.code === "reauth_required"
              ? t("Please sign out and sign in again, then link it here.") : problemText(err, provider)));
          }
          link.disabled = false;
        }
      });
      card.appendChild(el("div", { class: "pending-card__way" }, link));
    } else {
      card.appendChild(el("p", {}, t("Sign in below the way you always do. After that you are asked to confirm the link.")));
    }
    if (pending.bot_link) {
      card.appendChild(el("p", { class: "subtitle" },
        t("This account was found because the Garage16 bot on Discord knows you as its driver. Not your account? Send /unlink to the bot in Discord, then start again here.")));
    }
    if (pending.code_possible) {
      const way = el("div", { class: "pending-card__way" });
      way.appendChild(el("p", {}, t("Or have a code sent to the email address of that account.")));
      way.appendChild(el("p", { class: "subtitle" },
        t("If that address was never confirmed, the code also ends the account's password, connected PCs, API keys and other sign-ins.")));
      const send = el("button", { class: "btn btn--ghost", type: "button" }, pending.code_sent ? t("Send a new code") : t("Send code"));
      send.addEventListener("click", async () => {
        send.disabled = true;
        out.replaceChildren();
        try {
          await api.authPendingSendCode();
          await again(null);
        } catch (err) {
          if (!(await changed(err))) out.replaceChildren(notice("error", problemText(err, provider)));
          send.disabled = false;
        }
      });
      if (pending.code_sent) codeForm(t("We sent a code to the account's email address (check the spam folder too).")).forEach((n) => way.appendChild(n));
      way.appendChild(send);
      card.appendChild(way);
    }
  } else if (pending.stage === "code") {
    card.appendChild(el("h2", {}, t("Enter the code")));
    codeForm(t("We sent a code to {0} (check the spam folder too).", [pending.email || "—"])).forEach((n) => card.appendChild(n));
    const change = el("button", { class: "btn btn--ghost", type: "button" }, t("Change email or send a new code"));
    change.addEventListener("click", async () => {
      change.remove();
      out.replaceChildren();
      card.querySelectorAll("form, p").forEach((n) => n.remove());
      card.insertBefore(await signupForm(), out);
    });
    card.appendChild(change);
  } else {
    card.appendChild(el("h2", {}, t("Finish your account")));
    card.appendChild(el("p", { class: "subtitle" }, t("You signed in with {0}. Garage16 still needs a few things.", [name])));
    card.appendChild(await signupForm());
  }
  card.appendChild(out);
  card.appendChild(el("div", { class: "pending-card__cancel" }, cancel));
  box.replaceChildren(card);
  onStage(pending.stage);
}

/** The desktop client asks to be connected: the driver types its code, sees the PC's name and a warning, and confirms. */
export function renderConnect(box) {
  if (!clientAsks()) return;
  const card = el("div", { class: "card connect-card" });
  const title = () => el("h2", {}, t("Connect a PC"));
  const out = output();
  const warning = () => notice("basic", t("Only confirm if you started this yourself just now in the Garage16 client on your own PC. Whoever sent you a code or a link wants to get into your account."));

  const askCode = (message = null) => {
    const codeField = field("connectCode", t("Code shown in the Garage16 client"), { type: "text", maxlength: "20", autocomplete: "off", autocapitalize: "characters", spellcheck: "false" });
    const cancel = el("button", { class: "btn btn--ghost", type: "button" }, t("Cancel"));
    cancel.addEventListener("click", () => { forgetAsked(); box.replaceChildren(); });
    out.replaceChildren(...(message ? [notice("error", message)] : []));
    card.replaceChildren(title(),
      el("p", { class: "subtitle" }, t("A Garage16 client asks to connect to your account. Type the code that it shows on your PC.")),
      form([codeField], t("Continue"), out, null, async () => {
        const code = codeField.querySelector("input").value.trim();
        if (!code) return out.replaceChildren(notice("error", t("Please enter the code.")));
        return decide(code, await api.clientLookup(code));
      }),
      warning(), out, el("div", { class: "pending-card__cancel" }, cancel));
  };

  const decide = (code, asked) => {
    const confirm = el("button", { class: "btn", type: "button" }, t("Confirm and connect"));
    const reject = el("button", { class: "btn btn--ghost", type: "button" }, t("Reject"));
    const send = async (approve) => {
      confirm.disabled = reject.disabled = true;
      out.replaceChildren();
      try {
        await api.clientDecide(code, approve);
        forgetAsked();
        card.replaceChildren(title(), approve
          ? notice("success", t("Connected. You can close this page and go back to the Garage16 client."))
          : notice("basic", t("Rejected. Nothing was connected.")));
      } catch (err) {
        if (err.code === "unknown_code") return askCode(problemText(err));
        out.replaceChildren(notice("error", problemText(err)));
        confirm.disabled = reject.disabled = false;
      }
      return null;
    };
    confirm.addEventListener("click", () => send(true));
    reject.addEventListener("click", () => send(false));
    out.replaceChildren();
    card.replaceChildren(title(),
      el("div", { class: "connect-code", "data-code": "1" }, asked.code),
      el("p", {}, [t("Name given by the PC: {0}", [asked.device_name]), asked.client_version ? ` · Garage16 ${asked.client_version}` : ""]),
      el("p", { class: "subtitle" }, t("Every PC chooses this name itself. Once connected, it can upload laps and open your account until you disconnect it.")),
      warning(), el("div", { class: "account-actions" }, [confirm, reject]), out);
  };

  askCode();
  box.replaceChildren(card);
}
