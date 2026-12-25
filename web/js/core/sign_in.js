// sign_in.js — V1.1 C2: Google, Discord and Steam on the website. What the server offers, the buttons, the messages for
// its error words, and what the address says after the way back.
//
// Only fixed texts are shown: nothing from the address is put into the page, and no address is taken from it.

import { api, API_BASE_URL } from "./api.js";
import { inDesktopApp } from "./app_bridge.js";
import { el } from "./format.js";
import { t } from "./i18n.js";

const NAMES = { google: "Google", discord: "Discord", steam: "Steam" };
// where the server sends the browser after a sign-in: the account page takes the session over from there
export const AFTER_SERVICE = "/account?auth=signed_in";

export const hooks = { go: (address) => window.location.assign(address) };

export const providerName = (id) => (Object.prototype.hasOwnProperty.call(NAMES, id) ? NAMES[id] : t("the service"));

const NOTHING = { providers: [], client: false };

/** What this server offers. A server without it (older, or nothing set up) offers nothing: the page stays as before. */
export async function offeredSignIn() {
  try {
    const answer = await api.authProviders();
    const providers = (answer.providers || []).filter((p) => Object.prototype.hasOwnProperty.call(NAMES, p.id));
    return { providers, client: !!answer.client_browser_sign_in };
  } catch {
    return NOTHING;
  }
}

/** A plain link to the service (a full page load, not the router: the address starts with /api/). That a client asked
 * goes along in the way back. */
function startAddress(id) {
  const back = clientAsks() ? `${AFTER_SERVICE}#connect` : AFTER_SERVICE;
  return `${API_BASE_URL}/api/v1/auth/${id}/start?return_to=${encodeURIComponent(back)}`;
}

// Google refuses to sign anybody in inside an embedded window like the desktop app's
const usable = (providers) => (inDesktopApp() ? providers.filter((p) => p.id !== "google") : providers);

/** The buttons under a form, or null when there is nothing to offer. `signUp`: under the registration form. */
export function serviceButtons(providers, { signUp = false } = {}) {
  if (!providers.length) return null;
  const links = usable(providers).map((p) => el("a", { class: "btn btn--ghost", href: startAddress(p.id), "data-provider": p.id },
    signUp ? t("Sign up with {0}", [providerName(p.id)]) : t("Sign in with {0}", [providerName(p.id)])));
  const hint = links.length < providers.length
    ? el("p", { class: "sso__hint" }, t("Google does not allow signing in inside this window. Use garage16 in your normal browser for that.")) : null;
  return el("div", { class: "sso" }, [el("div", { class: "sso__or" }, t("or")), ...links, hint]);
}

const TEXTS = {
  cancelled: (n) => t("The sign-in with {0} was cancelled. Nothing was changed.", [n]),
  state: (n) => t("This sign-in with {0} is no longer valid. Please start again.", [n]),
  unavailable: (n) => t("{0} could not be reached. Please try again later or sign in another way.", [n]),
  refused: (n) => t("The answer from {0} could not be confirmed. Please start again.", [n]),
  locked: () => t("This account has been locked."),
  too_many: () => t("Too many attempts. Please wait a few minutes and try again."),
  already_linked: (n) => t("This {0} account is already linked to another Garage16 driver.", [n]),
  provider_linked: (n) => t("Another {0} account is already linked to your account. Unlink it first.", [n]),
  discord_mismatch: () => t("The Discord bot knows you with a different Discord account. Use that one, or unlink the bot first."),
  session: () => t("You were no longer signed in to the same account. Sign in and try again."),
  wrong_account: (n) => t("That {0} account is not linked to your Garage16 account. Use the linked one.", [n]),
  no_pending: () => t("This sign-in has expired. Please start again."),
  existing_account: () => t("There is already a Garage16 account with this email address."),
  wrong_code: () => t("That code is not right."),
  code_ended: () => t("This code can no longer be used (entered wrongly too often, or replaced). Have a new one sent."),
  name_taken: () => t("That driver name is already taken — please choose another one."),
  other_account: () => t("You are signed in to a different account than the one this belongs to."),
  reauth_required: () => t("Please confirm that it is you first."),
  no_mailbox: () => t("There is no email address a code could be sent to. Sign in the way you always do."),
  mail_failed: () => t("The email could not be sent. Please try again later."),
  wrong_password: () => t("Current password is incorrect."),
  last_way: () => t("This is your last way to sign in. Set a password or link another service first."),
  not_linked: () => t("This service is not linked to your account."),
  session_required: () => t("Please sign in with your email and password or with a service for this — an auth token is not enough."),
  unknown_code: () => t("This code is unknown or has expired. Start again in the Garage16 client."),
  email_not_verified: () => t("Please confirm your email address first: open the link we emailed you."),
  terms_required: () => t("Please accept the current terms of use and the privacy policy first, then try again."),
};

export function errorText(code, provider) {
  return Object.prototype.hasOwnProperty.call(TEXTS, code) ? TEXTS[code](providerName(provider))
    : t("The sign-in did not work. Please start again.");
}

/** For a failed request: the fixed text of its error word, else what the server said. */
export function problemText(err, provider) {
  if (err.code && Object.prototype.hasOwnProperty.call(TEXTS, err.code)) return errorText(err.code, provider);
  return err.status === 429 ? TEXTS.too_many() : err.message;
}

// ------------------------------------------------------------------ the desktop client's code

// The client opens /account#connect. The code is never in that address and never filled in here: the driver reads it off
// the client and types it (server/accounts/client_sign_in.py says why). The page only remembers that a client asked, no
// longer than its code is valid; on the way to a service and back that travels in return_to.
const ASKED_MS = 10 * 60_000;
const ASKED = /#connect(=.*)?$/;
let askedUntil = 0;

export function keepAsked() {
  askedUntil = Date.now() + ASKED_MS;
}

/** The way back of an unfinished sign-in ("/account?auth=signed_in#connect"): nothing else of that address is used. */
export function keepAskedFrom(address) {
  if (ASKED.test(address || "")) keepAsked();
}

export const clientAsks = () => askedUntil > Date.now();

export function forgetAsked() {
  askedUntil = 0;
  if (window.history.state && window.history.state.connect) window.history.replaceState(null, "", window.location.href);
}

// ------------------------------------------------------------------ what the address says

/**
 * Reads /account?auth=… | ?auth_error=… | #connect, and takes what counts only once out of the address bar
 * (?auth=pending stays: a reload must show the unfinished sign-in again). That a client asked stays with this
 * history entry, so that a reload (the language switch) does not lose it.
 */
export function readArrival() {
  const { pathname, search, hash } = window.location;
  const query = new URLSearchParams(search);
  const auth = ["pending", "linked", "proven", "signed_in"].includes(query.get("auth")) ? query.get("auth") : null;
  const error = query.has("auth_error") ? query.get("auth_error") : null;
  const provider = Object.prototype.hasOwnProperty.call(NAMES, query.get("provider")) ? query.get("provider") : null;
  keepAskedFrom(hash);
  if (!clientAsks() && window.history.state && window.history.state.connect) keepAsked();
  const connect = hash.startsWith("#connect");
  if (error !== null || (auth && auth !== "pending") || connect) {
    window.history.replaceState(clientAsks() ? { connect: true } : null, "", pathname + (connect ? "" : hash));
  }
  return { auth, error, provider };
}
