// pages/account.js — signed-out: registration/restore form (auth.js).
// signed-in (V1.0.9): a short overview (email confirmed, PCs connected, Discord linked — what is
// missing leads to its section), then Profile, My PCs, Connections, Security, Storage (V1.2.1), Data and privacy.
// V1.1: unfinished sign-ins with a service and a PC asking to connect come first (account_signin.js), the ways to
// sign in are part of Security (account_ways.js).
// Every section loads on its own: a failed request shows its error there and nowhere else.

import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { el } from "../core/format.js";
import { renderAuth } from "./auth.js";
import { renderLlmCard } from "./account_llm.js";

import { locale, t } from "../core/i18n.js";
import { link } from "../core/link.js";
import { navigate } from "../core/router.js";
import { concealPasswords, passwordField } from "../core/password_field.js";
import { errorText, problemText, providerName, readArrival, clientAsks } from "../core/sign_in.js";
import { renderConnect, renderPending } from "./account_signin.js";
import { createWaysCard, reauthPrompt } from "./account_ways.js";
import { createStorageCard } from "./account_storage.js";
// jump marks: /account#<id> opens and shows that part (old links: #accountAdvanced, #accountData)
const MARKS = ["accountProfile", "accountPcs", "accountConnections", "accountSecurity", "accountStorage", "accountData",
  "accountAdvanced", "devicesCard", "llmCard", "verifyBanner"];

const notice = (kind, message) => el("div", { class: `notice notice--${kind}` }, message);
const output = () => el("div", { "aria-live": "polite" });
const loading = () => el("div", { class: "empty-state empty-state--loading account-loading" }, t("Loading …"));
const when = (iso) => (iso ? new Date(iso).toLocaleString(locale()) : "—");

// opens folded parts around (and) the target, then scrolls it below the sticky bar (CSS scroll-margin)
function reveal(page, id, { focus = false } = {}) {
  const target = MARKS.includes(id) ? page.querySelector(`#${id}`) : null;
  if (!target) return;
  for (let node = target; node && node !== page; node = node.parentElement) {
    if (node.tagName === "DETAILS") node.open = true;
  }
  if (focus) {
    const heading = target.querySelector("h2, h3, summary") || target;
    if (heading.tagName !== "SUMMARY") heading.setAttribute("tabindex", "-1");
    heading.focus({ preventScroll: true });
  }
  if (target.scrollIntoView) target.scrollIntoView({ block: "start" });
}

// a link to a part of this page. Handled here: a plain fragment navigation would make the router
// draw the whole page (and ask the server) again.
function jumpLink(page, id, label, attrs = {}) {
  const a = el("a", { href: `#${id}`, ...attrs }, label);
  a.addEventListener("click", (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    // an older mark in the address would otherwise win again after a reload
    if (MARKS.includes(window.location.hash.slice(1))) window.history.replaceState(null, "", window.location.pathname + window.location.search);
    reveal(page, id, { focus: true });
  });
  return a;
}

function section(id, title, children) {
  return el("section", { class: "account-section", id, "aria-labelledby": `${id}Title` },
    [el("h2", { id: `${id}Title` }, title), ...children]);
}

// The short overview: who you are, and the three things a new account still has to do.
function buildOverview(page, session) {
  const name = el("strong", { class: "account-profile__name" }, session.displayName);
  const signOutBtn = el("button", { class: "btn btn--ghost btn--sm", type: "button" }, t("Sign out"));
  const publicLink = session.driverId ? el("a", { class: "btn btn--ghost btn--sm", href: link.driver(session.driverId, session.displayName) }, t("My public profile")) : null;
  const row = (key, label) => el("li", { class: "account-status__row", "data-status": key }, [
    el("span", { class: "account-status__label" }, label),
    el("span", { class: "tag" }, "…"),
    el("span", { class: "account-status__action" }),
  ]);
  const list = el("ul", { class: "account-status", "aria-live": "polite" }, [row("email", t("Email")), row("pcs", t("My PCs")), row("discord", t("Discord"))]);
  const card = el("div", { class: "card account-profile" }, [
    el("div", { class: "account-profile__head" }, [
      el("div", {}, [name, session.driverId ? el("div", { class: "account-profile__id" }, `${t("Driver ID")} ${session.driverId}`) : null]),
      el("div", { class: "account-profile__actions" }, [publicLink, signOutBtn]),
    ]),
    list,
  ]);

  // kind: "valid" (done), "invalid" (needs you), "" (open); target: the section for what is missing
  function set(key, text, kind, target, action) {
    const item = list.querySelector(`[data-status="${key}"]`);
    const tag = item.querySelector(".tag");
    tag.className = kind ? `tag tag--${kind}` : "tag";
    tag.textContent = text;
    item.querySelector(".account-status__action").replaceChildren(...(target ? [jumpLink(page, target, action)] : []));
  }
  return { card, name, signOutBtn, publicLink, set };
}

// Back from Google, Discord or Steam: the browser has the session cookie, the page does not know it yet.
async function arriveSignedIn(container) {
  container.appendChild(loading());
  let who;
  try {
    who = await api.cookieWhoami();
  } catch {
    container.replaceChildren();
    renderAuth(container, { error: "" });
    return;
  }
  store.setSession({ driverId: who.driver_id, displayName: who.display_name, viaCookie: true });
  if (clientAsks()) return navigate("/account", { replace: true, from: container });
  try {
    const pending = await api.authPending();      // signed in with one service to link another one
    if (pending.stage === "existing_account") {
      return navigate(`/account?auth=pending&provider=${encodeURIComponent(pending.provider)}`, { replace: true, from: container });
    }
  } catch { /* nothing waiting */ }
  return navigate(who.email_verified === false ? "/account" : "/dashboard", { replace: true, from: container });
}

export async function renderAccount(container) {
  const arrival = readArrival();
  if (arrival.auth === "signed_in") {
    await arriveSignedIn(container);
    return;
  }
  if (!store.isSignedIn()) {
    renderAuth(container, arrival);
    return;
  }

  const session = store.getSession();
  const page = el("div", { class: "account" });
  container.appendChild(page);
  page.appendChild(el("h1", {}, t("Account")));
  page.appendChild(el("p", { class: "subtitle" }, t("Your profile, PCs, connections and data.")));

  if (arrival.error !== null) page.appendChild(notice("error", errorText(arrival.error, arrival.provider)));
  if (arrival.auth === "linked") page.appendChild(notice("success", t("{0} is now linked.", [providerName(arrival.provider)])));
  if (arrival.auth === "proven") page.appendChild(notice("success", t("Confirmed. For the next ten minutes you can do what needed it.")));
  if (clientAsks()) {
    const box = el("div");
    page.appendChild(box);
    renderConnect(box);
  }
  if (arrival.auth === "pending") {
    const box = el("div");
    page.appendChild(box);
    renderPending(box);
  }

  const overview = buildOverview(page, session);
  page.appendChild(overview.card);
  // An unconfirmed email blocks connecting the desktop client — say so at the top
  const verifyBanner = el("div", { "aria-live": "polite" });
  page.appendChild(verifyBanner);
  page.appendChild(el("nav", { class: "account-nav", "aria-label": t("Account sections") }, [
    ["accountProfile", t("Profile")], ["accountPcs", t("My PCs")], ["accountConnections", t("Connections")],
    ["accountSecurity", t("Security")], ["accountStorage", t("Storage")], ["accountData", t("Data and privacy")],
  ].map(([id, label]) => jumpLink(page, id, label))));

  overview.signOutBtn.addEventListener("click", async () => {
    try {
      await api.logout(); // clears the server-side session + cookie, if any
    } catch {
      /* proceed to sign out locally regardless */
    }
    store.signOut();
    navigate("/leaderboard");
  });

  // ------------------------------------------------------------------ profile: name, email, password
  const nameCard = el("div", { class: "card" });
  nameCard.appendChild(el("h3", {}, t("Driver name")));
  nameCard.appendChild(
    el("p", { class: "subtitle" }, t("This is the name other drivers see on leaderboards, in teams and in Discord. Changing it updates it everywhere, including your past laps."))
  );
  const nameInput = el("input", { id: "driverName", type: "text", maxlength: "60", autocomplete: "nickname" });
  nameInput.value = session?.displayName || "";
  const nameField = el("div", { class: "field" }, [el("label", { for: "driverName" }, t("Display name")), nameInput]);
  const nameBtn = el("button", { class: "btn", type: "submit" }, t("Save name"));
  const nameOut = output();
  const saveName = async () => {
    nameOut.innerHTML = "";
    const wanted = nameInput.value.trim();
    if (!wanted) {
      nameOut.appendChild(notice("error", t("Please enter a name.")));
      return;
    }
    nameBtn.disabled = true;
    try {
      const who = await api.updateDisplayName(wanted);
      store.setSession({ ...store.getSession(), displayName: who.display_name });
      nameInput.value = who.display_name;
      overview.name.textContent = who.display_name;
      if (overview.publicLink) overview.publicLink.setAttribute("href", link.driver(session.driverId, who.display_name));
      nameOut.appendChild(notice("success", t("Saved. You are now \"{0}\".", [who.display_name])));
    } catch (err) {
      nameOut.appendChild(notice("error", err.message));
    } finally {
      nameBtn.disabled = false;
    }
  };
  nameCard.appendChild(el("form", { novalidate: "novalidate", onSubmit: (e) => { e.preventDefault(); saveName(); } }, [nameField, nameBtn]));
  nameCard.appendChild(nameOut);

  const pwCard = el("div", { class: "card" });
  pwCard.appendChild(el("h3", {}, t("Email & Password")));
  pwCard.appendChild(
    el(
      "p",
      { class: "subtitle" },
      t("Set this once to unlock signing in with email+password instead of a saved token — and to be able to recover your account via \"Forgot password\" if you ever lose that token. Leave \"Current password\" blank the first time; fill it in when changing an existing password.")
    )
  );
  const verificationStatus = el("div", { class: "account-verification", "aria-live": "polite" }, loading());
  pwCard.appendChild(verificationStatus);

  let email = null;          // what the server said last: { address, verified }
  async function loadVerificationStatus({ quiet = false } = {}) {
    let who;
    try {
      who = await api.whoami();
    } catch {
      if (!quiet && !email) {   // the form below still works without this
        verificationStatus.innerHTML = "";
        overview.set("email", t("not checked"), "", "accountProfile", t("Show"));
      }
      return;
    }
    const next = { address: who.email || null, verified: !!who.email_verified };
    // looked again after coming back to the tab and nothing changed: leave the messages standing
    if (quiet && email && email.address === next.address && email.verified === next.verified) return;
    email = next;
    verificationStatus.innerHTML = "";
    verifyBanner.innerHTML = "";
    if (!who.email) {
      overview.set("email", t("no email yet"), "invalid", "accountProfile", t("Add email and password"));
      return;
    }
    if (who.email_verified) overview.set("email", t("confirmed"), "valid");
    else overview.set("email", t("not confirmed"), "invalid", "accountProfile", t("Confirm email"));
    if (!who.email_verified) {
      verifyBanner.appendChild(el("div", { class: "notice notice--basic", id: "verifyBanner" },
        t("Please confirm your email address — open the link we sent to {0}. The desktop client connects only after that. You can send the link again below.", [who.email])));
    }
    verificationStatus.appendChild(el("div", { class: "card-row" }, [
      el("span", {}, who.email),
      el("span", { class: `tag ${who.email_verified ? "tag--valid" : "tag--invalid"}` }, who.email_verified ? t("verified") : t("not verified")),
    ]));
    if (!who.email_verified) {
      const resendBtn = el("button", { class: "btn btn--ghost", type: "button", style: "margin-top:8px;" }, t("Resend verification email"));
      const resendOut = output();
      resendBtn.addEventListener("click", async () => {
        resendBtn.disabled = true;
        resendOut.innerHTML = "";
        try {
          await api.resendVerificationEmail();
          resendOut.appendChild(notice("success", t("Verification email sent — check your inbox.")));
        } catch (err) {
          resendOut.appendChild(notice("error", err.message));
        } finally {
          resendBtn.disabled = false;
        }
      });
      verificationStatus.appendChild(resendBtn);
      verificationStatus.appendChild(resendOut);
    }
  }

  // the link in the email opens elsewhere: look again when this tab is used again (only while unconfirmed)
  const recheck = () => {
    if (!page.isConnected) {
      window.removeEventListener("focus", recheck);
      document.removeEventListener("visibilitychange", recheck);
      return;
    }
    if (document.visibilityState !== "hidden" && email && email.address && !email.verified && store.isSignedIn()) loadVerificationStatus({ quiet: true });
  };
  window.addEventListener("focus", recheck);
  document.addEventListener("visibilitychange", recheck);

  const pwEmailField = el("div", { class: "field" }, [
    el("label", { for: "pwEmail" }, t("Email")),
    el("input", { id: "pwEmail", type: "email", autocomplete: "email" }),
  ]);
  const pwCurrentField = passwordField("pwCurrent", t("Current password (leave blank if you've never set one)"), { autocomplete: "current-password" });
  const pwNewField = passwordField("pwNew", t("New password (min. 10 characters)"), { autocomplete: "new-password", "aria-describedby": "pwHint" });
  const ways = createWaysCard({ onPasswordJump: () => reveal(page, "accountProfile", { focus: true }) });
  const pwSaveBtn = el("button", { class: "btn btn--ghost", type: "submit" }, t("Save"));
  const pwOut = output();
  const savePassword = async () => {
    const address = pwEmailField.querySelector("input").value.trim();
    const currentPassword = pwCurrentField.querySelector("input").value;
    const newPassword = pwNewField.querySelector("input").value;
    if (!address || !newPassword) return;
    concealPasswords(pwCard);
    pwSaveBtn.disabled = true;
    pwOut.innerHTML = "";
    try {
      await api.setPassword({ email: address, newPassword, currentPassword });
      pwOut.appendChild(notice("success", t("Saved. If this is a new or changed email, check your inbox to verify it.")));
      if (currentPassword) pwOut.appendChild(notice("success", t("Your other browsers were signed out. Connected PCs stay connected.")));
      pwCurrentField.querySelector("input").value = "";
      pwNewField.querySelector("input").value = "";
      await Promise.all([loadVerificationStatus(), loadSessions(), ways.load()]);   // other sign-ins have ended
    } catch (err) {
      if (err.code === "reauth_required") {
        reauthPrompt(pwOut, ways.state, "/account?auth=proven#accountProfile",
          t("Confirm that it is you first, then save the password again."));
      } else pwOut.appendChild(notice("error", err.code === "wrong_password" ? problemText(err) : err.message));
    } finally {
      pwSaveBtn.disabled = false;
    }
  };
  pwCard.appendChild(el("form", { novalidate: "novalidate", onSubmit: (e) => { e.preventDefault(); savePassword(); } }, [
    pwEmailField, pwCurrentField, pwNewField,
    el("p", { class: "account-hint", id: "pwHint" }, t("When you change your password: your other sign-ins end, connected PCs stay connected.")),
    pwSaveBtn,
  ]));
  pwCard.appendChild(pwOut);
  page.appendChild(section("accountProfile", t("Profile"), [nameCard, pwCard]));

  // ------------------------------------------------------------------ my PCs: one token per PC
  const devicesCard = el("div", { class: "card", id: "devicesCard" });
  devicesCard.appendChild(el("h3", {}, t("Connected PCs")));
  devicesCard.appendChild(el("p", { class: "subtitle" },
    t("Every PC on which you connected the Garage16 desktop client with your email and password. Disconnect a PC you no longer use — it then shows \"Reconnect account…\".")));
  const devicesBox = el("div", {}, loading());
  devicesCard.appendChild(devicesBox);
  async function loadDevices() {
    let devices;
    try {
      devices = await api.myDevices();
    } catch (err) {
      devicesBox.replaceChildren(notice("error", err.message));
      overview.set("pcs", t("not checked"), "", "accountPcs", t("Show"));
      return;
    }
    if (devices.length) overview.set("pcs", t("{0} connected", [devices.length]), "valid");
    else overview.set("pcs", t("none connected"), "", "accountPcs", t("Connect a PC"));
    if (!devices.length) {
      devicesBox.replaceChildren(
        el("div", { class: "empty-state" }, t("No PC connected with email and password yet.")),
        el("a", { class: "btn btn--ghost account-setup", href: "/setup" }, t("Setup guide")),
      );
      return;
    }
    devicesBox.replaceChildren(...devices.map((d) => {
      const btn = el("button", { class: "btn btn--ghost", type: "button", "data-device": String(d.id) }, t("Disconnect"));
      btn.addEventListener("click", async () => {
        if (!window.confirm(t("Disconnect \"{0}\"? Its Garage16 client stops uploading until you sign in there again.", [d.name]))) return;
        btn.disabled = true;
        try {
          await api.revokeDevice(d.id);
          await loadDevices();
          const heading = page.querySelector("#accountPcsTitle");   // the button is gone: keep the focus nearby
          heading.setAttribute("tabindex", "-1");
          heading.focus({ preventScroll: true });
        } catch (err) {
          devicesBox.appendChild(notice("error", err.message));
          btn.disabled = false;
        }
      });
      let upload = null;
      if ("last_upload_at" in d) {   // a server before 1.0.9 does not say
        upload = d.last_upload_at
          ? t("Client {0} · last upload {1}", [d.client_version || "?", when(d.last_upload_at)])
          : t("No upload recorded yet.");
      }
      return el("div", { class: "card-row" }, [
        el("div", {}, [
          el("strong", {}, d.name),
          upload ? el("div", { class: "account-meta" }, upload) : null,
          el("div", { class: "account-meta" }, t("Connected {0} · last used {1}", [when(d.created_at), when(d.last_used_at)])),
        ]),
        btn,
      ]);
    }));
  }

  // --- technical credentials of the desktop client (folded away) ---
  const credentialsCard = el("div", { class: "card" });
  credentialsCard.appendChild(el("h3", {}, t("Desktop Client Credentials")));
  credentialsCard.appendChild(
    el(
      "p",
      { class: "subtitle" },
      t("These belong to the recorder client on your PC, not to this browser. Rotate a credential if you're just being careful: the old one stops working and you keep your identity. Revoke only if a token actually leaked: it disconnects the desktop client at once and can't be undone from here.")
    )
  );

  const rotateTokenBtn = el("button", { class: "btn btn--ghost", type: "button" }, t("Rotate auth token"));
  const rotateSecretBtn = el("button", { class: "btn btn--ghost", type: "button" }, t("Rotate client secret"));
  const revokeBtn = el("button", { class: "btn btn--ghost", type: "button" }, t("Revoke desktop client access"));
  const securityOut = output();

  // V1.1.2: without a sign-in a moment ago the server asks for the password
  const credentialProblem = (err, retry) => {
    if (err.code === "reauth_required") {
      reauthPrompt(securityOut, ways.state, "/account?auth=proven#accountSecurity", t("Confirm that it is you first, then try it once more."), retry);
    } else securityOut.appendChild(notice("error", err.code === "wrong_password" ? problemText(err) : err.message));
  };

  const rotateToken = async (password) => {
    rotateTokenBtn.disabled = true;
    securityOut.innerHTML = "";
    try {
      const res = await api.rotateToken(password);
      // Deliberately NOT merged into store.getSession(): that would leak
      // this desktop-client credential into a cookie-based web session's
      // persisted localStorage entry, exactly what V0.7.2 moves away
      // from. Show it for copying, same as rotateSecret below — nothing
      // about this browser's own sign-in state changes.
      securityOut.appendChild(
        el("div", { class: "credential-box" }, [
          t("New auth token — the desktop client is now disconnected. Click \"Reconnect account…\" in the Garage16 window and sign in with your email and password (or paste this token there):"),
          el("code", {}, res.auth_token),
        ])
      );
    } catch (err) {
      credentialProblem(err, rotateToken);
    } finally {
      rotateTokenBtn.disabled = false;
    }
  };
  rotateTokenBtn.addEventListener("click", () => rotateToken());

  const rotateSecret = async (password) => {
    rotateSecretBtn.disabled = true;
    securityOut.innerHTML = "";
    try {
      const res = await api.rotateSecret(password);
      securityOut.appendChild(
        el("div", { class: "credential-box" }, [
          t("New client secret — the desktop client is now disconnected. Click \"Reconnect account…\" in the Garage16 window and sign in with your email and password (or paste this secret there):"),
          el("code", {}, res.client_secret),
        ])
      );
    } catch (err) {
      credentialProblem(err, rotateSecret);
    } finally {
      rotateSecretBtn.disabled = false;
    }
  };
  rotateSecretBtn.addEventListener("click", () => rotateSecret());

  revokeBtn.addEventListener("click", async () => {
    if (!window.confirm(t("This disconnects your desktop LMU client immediately, with no way back in for it. This browser stays signed in. Continue?"))) {
      return;
    }
    revokeBtn.disabled = true;
    try {
      await api.revokeSession();
      securityOut.innerHTML = "";
      securityOut.appendChild(el("div", { class: "notice notice--success" }, t("Desktop client access revoked.")));
    } catch (err) {
      securityOut.appendChild(el("div", { class: "notice notice--error" }, err.message));
    } finally {
      revokeBtn.disabled = false;
    }
  });

  credentialsCard.appendChild(el("div", { class: "account-actions" }, [rotateTokenBtn, rotateSecretBtn, revokeBtn]));
  credentialsCard.appendChild(securityOut);
  const advanced = el("details", { class: "fold", id: "accountAdvanced" }, [el("summary", {}, t("Advanced")), credentialsCard]);
  page.appendChild(section("accountPcs", t("My PCs"), [devicesCard, advanced]));

  // ------------------------------------------------------------------ connections: Discord, AI assistants
  const discordCard = el("div", { class: "card", id: "discordCard" }, [el("h3", {}, t("Link Discord")), loading()]);
  const llmCard = el("div", { class: "card", id: "llmCard" }, [el("h3", {}, t("AI assistants (LLM)")), loading()]);
  page.appendChild(section("accountConnections", t("Connections"), [discordCard, llmCard]));
  const showDiscord = (linked) => {
    if (linked === null) overview.set("discord", t("not checked"), "", "accountConnections", t("Show"));
    else if (linked) overview.set("discord", t("linked"), "valid");
    else overview.set("discord", t("not linked"), "", "accountConnections", t("Link Discord"));
  };

  // ------------------------------------------------------------------ security: this account's web sign-ins
  const sessionsCard = el("div", { class: "card" });
  sessionsCard.appendChild(el("h3", {}, t("Where you are signed in")));
  const sessionsIntro = el("p", { class: "subtitle" }, t("Browsers/devices currently signed in with your email and password."));
  sessionsCard.appendChild(sessionsIntro);
  const sessionsBox = el("div", {}, loading());
  const logoutAllBtn = el("button", { class: "btn btn--ghost account-signout-all", type: "button" }, t("Sign out everywhere"));
  const sessionsOut = output();

  async function loadSessions() {
    try {
      const sessions = await api.mySessions();
      if (!sessions.length) {
        sessionsBox.replaceChildren(el("div", { class: "empty-state" }, t("No active email/password sessions.")));
        return;
      }
      sessionsBox.replaceChildren(...sessions.map((s) => {
        const label = s.is_current ? t("This device — now") : s.user_agent || t("Unknown device");
        let btn = null;
        if (!s.is_current) {
          btn = el("button", { class: "btn btn--ghost", type: "button" }, t("Sign out"));
          btn.addEventListener("click", async () => {
            btn.disabled = true;
            try {
              await api.revokeSessionById(s.id);
              await loadSessions();
            } catch (err) {
              sessionsOut.appendChild(notice("error", err.message));
              btn.disabled = false;
            }
          });
        }
        return el("div", { class: "card-row" }, [
          el("div", {}, [
            el("strong", {}, label),
            el("div", { class: "account-meta" }, t("Signed in {0}", [when(s.created_at)])),
          ]),
          btn,
        ]);
      }));
    } catch (err) {
      sessionsBox.replaceChildren(notice("error", err.message));
    }
  }

  logoutAllBtn.addEventListener("click", async () => {
    if (!window.confirm(t("This signs this and every other browser out immediately. Continue?"))) return;
    logoutAllBtn.disabled = true;
    try {
      await api.logoutAllDevices();
    } catch {
      /* proceed to sign out locally regardless */
    }
    store.signOut();
    navigate("/leaderboard");
  });

  sessionsCard.appendChild(sessionsBox);
  sessionsCard.appendChild(logoutAllBtn);
  sessionsCard.appendChild(sessionsOut);
  page.appendChild(section("accountSecurity", t("Security"), [ways.card, sessionsCard]));
  // with services there are sessions that came in without a password
  ways.onShown = () => { sessionsIntro.textContent = t("Browsers/devices currently signed in to your account."); };

  const storage = createStorageCard();   // V1.2.1
  page.appendChild(section("accountStorage", t("Storage"), [storage.card]));

  // ------------------------------------------------------------------ data and privacy, at the very bottom
  const privacyCard = el("div", { class: "card" });
  privacyCard.appendChild(
    el(
      "p",
      { class: "subtitle" },
      t("Export everything Garage16 has stored about you, or permanently delete your account.")
    )
  );

  const exportBtn = el("button", { class: "btn btn--ghost", type: "button" }, t("Download my data (JSON)"));
  const exportOut = output();
  exportBtn.addEventListener("click", async () => {
    exportBtn.disabled = true;
    exportOut.innerHTML = "";
    try {
      const data = await api.exportMyData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const download = el("a", { href: url, download: `garage16-export-${data.driver_id}.json` });
      document.body.appendChild(download);
      download.click();
      download.remove();
      URL.revokeObjectURL(url);
      exportOut.appendChild(el("div", { class: "notice notice--success" }, t("Export downloaded.")));
    } catch (err) {
      exportOut.appendChild(el("div", { class: "notice notice--error" }, err.message));
    } finally {
      exportBtn.disabled = false;
    }
  });

  const deleteBtn = el("button", { class: "btn btn--danger", type: "button" }, t("Delete account"));
  const deleteOut = output();
  const confirmDelete = () => reauthPrompt(deleteOut, ways.state, "/account?auth=proven#accountData",
    t("Confirm that it is you first, then press Delete account again."), deleteAccount);
  const deleteAccount = async (password) => {
    deleteBtn.disabled = true;
    deleteOut.innerHTML = "";
    try {
      await api.deleteMyAccount(password);
      store.signOut();
      navigate("/leaderboard");
    } catch (err) {
      if (err.code === "reauth_required") confirmDelete();
      else deleteOut.appendChild(notice("error", err.code === "wrong_password" ? problemText(err) : err.message));
      deleteBtn.disabled = false;
    }
  };
  deleteBtn.addEventListener("click", async () => {
    // an account without a password: a fresh sign-in at its service first (the server insists on it, too)
    const state = ways.state;
    if (state && !state.has_password && !state.proven && state.linked.length) {
      confirmDelete();
      return;
    }
    if (
      !window.confirm(
        t("This permanently deletes your driver profile, every lap you've uploaded, team memberships, and your Discord link. There is no undo. Continue?")
      )
    ) {
      return;
    }
    await deleteAccount();
  });

  privacyCard.appendChild(exportBtn);
  privacyCard.appendChild(exportOut);
  privacyCard.appendChild(el("div", { class: "account-delete" }, [deleteBtn, deleteOut]));
  page.appendChild(section("accountData", t("Data and privacy"), [privacyCard]));

  // ------------------------------------------------------------------ load: each part on its own
  // A jump mark in the address: show it now and again as parts above it arrive — until the driver
  // scrolls, clicks or types.
  let mark = window.location.hash.slice(1);
  const release = () => { mark = ""; };
  const events = ["wheel", "touchstart", "pointerdown", "keydown"];
  events.forEach((name) => window.addEventListener(name, release, { passive: true }));
  const keepMark = () => { if (mark && page.isConnected) reveal(page, mark); };
  keepMark();
  const jobs = [
    loadVerificationStatus(),
    loadDevices(),
    renderDiscordCard(discordCard, showDiscord),
    renderLlmCard(llmCard),
    loadSessions(),
    ways.load(),
    storage.load(),
  ];
  await Promise.allSettled(jobs.map((job) => job.finally(keepMark)));
  events.forEach((name) => window.removeEventListener(name, release));
}

// The Discord card: shows whether this driver is linked, and either offers
// a one-time "profile link token" to run as `/link <code>` in Discord, or
// (when linked) an Unlink button. Re-renders itself after every change; `onState(linked)` hears what
// it shows (null: could not be checked), for the overview.
export async function renderDiscordCard(card, onState = () => {}) {
  let linked = false;
  let failed = null;
  try {
    linked = (await api.discordStatus()).linked;
  } catch (err) {
    failed = err;
  }
  // the old content stays until the answer is there, so nothing jumps
  card.innerHTML = "";
  card.appendChild(el("h3", {}, t("Link Discord")));
  onState(failed ? null : linked);
  if (failed) {
    card.appendChild(el("div", { class: "notice notice--error" }, failed.message));
    return;
  }

  if (linked) {
    card.appendChild(
      el("div", { class: "card-row" }, [
        el("span", {}, t("Discord")),
        el("span", { class: "tag tag--valid" }, t("linked")),
      ])
    );
    card.appendChild(
      el(
        "p",
        { class: "subtitle" },
        t("Your Discord account is linked to this driver, so the Garage16 bot's commands (/pb, /teambest, …) know who you are. Unlink it to connect a different Discord account.")
      )
    );
    const unlinkBtn = el("button", { class: "btn btn--ghost" }, t("Unlink Discord"));
    const out = el("div");
    unlinkBtn.addEventListener("click", async () => {
      if (!window.confirm(t("Unlink your Discord account from this driver?"))) return;
      unlinkBtn.disabled = true;
      try {
        await api.unlinkDiscord();
        await renderDiscordCard(card, onState);
      } catch (err) {
        out.appendChild(el("div", { class: "notice notice--error" }, err.message));
        unlinkBtn.disabled = false;
      }
    });
    card.appendChild(unlinkBtn);
    card.appendChild(out);
    return;
  }

  card.appendChild(
    el(
      "p",
      { class: "subtitle" },
      t("Connect your Discord account so the Garage16 bot knows who you are. 1) Generate a link code here. 2) Paste the command it shows into a channel on your Discord server where the Garage16 bot is present — only you see the bot's reply. The code works once and expires after 10 minutes. Only ever use codes you generated yourself here.")
    )
  );
  const genBtn = el("button", { class: "btn" }, t("Generate link code"));
  const out = el("div");
  let pollTimer = null;
  let countdownTimer = null;

  function stopTimers() {
    if (pollTimer) clearInterval(pollTimer);
    if (countdownTimer) clearInterval(countdownTimer);
    pollTimer = countdownTimer = null;
  }

  genBtn.addEventListener("click", async () => {
    genBtn.disabled = true;
    stopTimers();
    out.innerHTML = "";
    try {
      const res = await api.createDiscordLinkCode();
      const expiresAt = Date.now() + res.expires_in_seconds * 1000;

      const remaining = el("span", { class: "subtitle" }, "");
      const copyBtn = el("button", { class: "btn btn--ghost" }, t("Copy command"));
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(res.command);
          copyBtn.textContent = t("Copied");
        } catch {
          copyBtn.textContent = t("Select and copy the command above");
        }
      });
      out.appendChild(
        el("div", { class: "credential-box" }, [
          el("div", {}, t("Run in Discord:")),
          el("code", { style: "font-size:1.2em;" }, res.command),
          el("div", {}, [remaining]),
        ])
      );
      out.appendChild(copyBtn);

      const tick = () => {
        const left = Math.max(0, Math.round((expiresAt - Date.now()) / 1000));
        remaining.textContent = left > 0 ? t("expires in {0}:{1}", [Math.floor(left / 60), String(left % 60).padStart(2, "0")]) : t("expired — generate a new code");
        if (left === 0) stopTimers();
      };
      tick();
      countdownTimer = setInterval(tick, 1000);

      // Flip the card to "linked" as soon as the bot has redeemed the
      // code — no manual refresh. Stops when the card leaves the page,
      // the code expires, or the link happens.
      pollTimer = setInterval(async () => {
        if (!card.isConnected) return stopTimers();
        try {
          if ((await api.discordStatus()).linked) {
            stopTimers();
            await renderDiscordCard(card, onState);
          }
        } catch {
          /* transient — try again on the next tick */
        }
      }, 3000);
    } catch (err) {
      out.appendChild(el("div", { class: "notice notice--error" }, err.message));
    } finally {
      genBtn.disabled = false;
    }
  });
  card.appendChild(genBtn);
  card.appendChild(out);
}
