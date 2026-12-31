// pages/teams.js — POST /teams, POST /teams/join, GET /teams/mine.

import { api } from "../core/api.js";
import { store } from "../core/state.js";
import { el, roleLabel } from "../core/format.js";
import { loadError } from "../core/load_error.js";
import { renderSignInPrompt } from "./auth.js";

import { t } from "../core/i18n.js";
import { link } from "../core/link.js";
import { navigate } from "../core/router.js";
export async function renderTeams(container) {
  if (!store.isSignedIn()) {
    renderSignInPrompt(container, t("Sign in to manage teams."));
    return;
  }

  container.appendChild(el("h1", {}, t("Teams")));
  container.appendChild(
    el("p", { class: "subtitle" }, t("Teams share a best-lap board and can get their own Discord announcements."))
  );
  // V1.0.6: how a team gets its Discord channel (the invite code shown on each team below is what /link_team asks for)
  container.appendChild(
    el("p", { class: "subtitle", "data-discord-hint": "1" }, [
      t("To connect Discord, add the Garage16 bot to your server and run /link_team in a channel with your team's invite code (shown next to each team below). "),
      el("a", { href: "/discord" }, t("Discord guide →")),
    ])
  );

  // --- pending invitations addressed to me ---
  const invitesBox = el("div", { class: "section" });
  container.appendChild(invitesBox);

  async function loadMyInvitations() {
    invitesBox.innerHTML = "";
    let invites = [];
    try {
      invites = await api.myInvitations();
    } catch {
      return; // quietly skip — this section is a convenience, not core
    }
    const pending = invites.filter((i) => i.status === "pending");
    if (!pending.length) return;

    invitesBox.appendChild(el("h2", {}, t("Invitations")));
    const card = el("div", { class: "card" });
    pending.forEach((inv) => {
      const acceptBtn = el("button", { class: "btn" }, t("Accept"));
      const declineBtn = el("button", { class: "btn btn--ghost" }, t("Decline"));
      const rowOut = el("div");
      acceptBtn.addEventListener("click", async () => {
        acceptBtn.disabled = true;
        try {
          await api.acceptInvitation(inv.id);
          navigate(link.team(inv.team_id, inv.team_name));
        } catch (err) {
          rowOut.appendChild(el("div", { class: "notice notice--error" }, err.message));
          acceptBtn.disabled = false;
        }
      });
      declineBtn.addEventListener("click", async () => {
        declineBtn.disabled = true;
        try {
          await api.declineInvitation(inv.id);
          await loadMyInvitations();
        } catch (err) {
          rowOut.appendChild(el("div", { class: "notice notice--error" }, err.message));
          declineBtn.disabled = false;
        }
      });
      card.appendChild(
        el("div", { class: "card-row" }, [
          el("div", {}, [
            el("strong", {}, inv.team_name),
            el("div", { class: "subtitle", style: "margin:2px 0 0;" }, t("Invited by {0}", [inv.created_by_display_name])),
          ]),
          el("div", { class: "inline-form" }, [acceptBtn, declineBtn]),
        ])
      );
      card.appendChild(rowOut);
    });
    invitesBox.appendChild(card);
  }

  const listBox = el("div", { class: "section" });
  container.appendChild(listBox);

  async function loadTeams() {
    listBox.innerHTML = "";
    listBox.appendChild(el("h2", {}, t("Your teams")));
    try {
      const teams = await api.myTeams();
      if (!teams.length) {
        listBox.appendChild(el("div", { class: "empty-state" }, t("You're not on a team yet — create one or join with an invite code.")));
        return;
      }
      const card = el("div", { class: "card" });
      teams.forEach((item) => {
        // V1.1.2: a code that got into the wrong hands can be replaced
        let newCode = null;
        if (item.role === "owner" || item.role === "admin") {
          newCode = el("button", { class: "btn btn--ghost btn--sm", type: "button" }, t("New code"));
          newCode.addEventListener("click", async () => {
            if (!window.confirm(t("The old invite code stops working. Continue?"))) return;
            newCode.disabled = true;
            try {
              await api.newInviteCode(item.id);
              await loadTeams();
            } catch (err) {
              card.appendChild(el("div", { class: "notice notice--error" }, err.message));
              newCode.disabled = false;
            }
          });
        }
        const row = el("div", { class: "card-row" }, [
          el("div", {}, [
            el("a", { href: link.team(item.id, item.name) }, [el("strong", {}, item.name)]),
            el("div", { class: "subtitle", style: "margin:2px 0 0;" }, t("{0} member(s) — {1}", [item.member_count, roleLabel(item.role)])),
          ]),
          el("div", { class: "inline-form" }, [el("span", { class: "tag" }, t("invite: {0}", [item.invite_code])), newCode]),
        ]);
        card.appendChild(row);
      });
      listBox.appendChild(card);
    } catch (err) {
      listBox.appendChild(loadError(err, loadTeams));
    }
  }

  // --- create team ---
  const createCard = el("div", { class: "card" });
  createCard.appendChild(el("h2", {}, t("Create a team")));
  const nameField = el("div", { class: "field" }, [
    el("label", { for: "teamName" }, t("Team name")),
    el("input", { id: "teamName", type: "text" }),
  ]);
  const createBtn = el("button", { class: "btn" }, t("Create"));
  const createOut = el("div");
  createBtn.addEventListener("click", async () => {
    const name = nameField.querySelector("input").value.trim();
    if (!name) return;
    createBtn.disabled = true;
    createOut.innerHTML = "";
    try {
      const team = await api.createTeam(name);
      createOut.appendChild(el("div", { class: "notice notice--success" }, t("Created \"{0}\" — invite code {1}", [team.name, team.invite_code])));
      nameField.querySelector("input").value = "";
      await loadTeams();
    } catch (err) {
      createOut.appendChild(el("div", { class: "notice notice--error" }, err.message));
    } finally {
      createBtn.disabled = false;
    }
  });
  createCard.appendChild(nameField);
  createCard.appendChild(createBtn);
  createCard.appendChild(createOut);

  // --- join team ---
  const joinCard = el("div", { class: "card" });
  joinCard.appendChild(el("h2", {}, t("Join a team")));
  const codeField = el("div", { class: "field" }, [
    el("label", { for: "inviteCode" }, t("Invite code")),
    el("input", { id: "inviteCode", type: "text", placeholder: t("e.g. 8F3KQ2LP") }),
  ]);
  const joinBtn = el("button", { class: "btn btn--ghost" }, t("Join"));
  const joinOut = el("div");
  joinBtn.addEventListener("click", async () => {
    const code = codeField.querySelector("input").value.trim();
    if (!code) return;
    joinBtn.disabled = true;
    joinOut.innerHTML = "";
    try {
      const team = await api.joinTeam(code);
      joinOut.appendChild(el("div", { class: "notice notice--success" }, t("Joined \"{0}\".", [team.name])));
      codeField.querySelector("input").value = "";
      await loadTeams();
    } catch (err) {
      joinOut.appendChild(el("div", { class: "notice notice--error" }, err.message));
    } finally {
      joinBtn.disabled = false;
    }
  });
  joinCard.appendChild(codeField);
  joinCard.appendChild(joinBtn);
  joinCard.appendChild(joinOut);

  container.appendChild(createCard);
  container.appendChild(joinCard);

  await loadMyInvitations();
  await loadTeams();
}
