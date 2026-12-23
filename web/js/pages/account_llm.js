// pages/account_llm.js — V1.0.4: "AI assistants" on the Account page. A driver the admin has
// switched on creates personal keys here and connects Claude, ChatGPT or another assistant to their
// own data (server/llm/). The key is shown once; only its first characters are kept for the list.

import { api, API_BASE_URL } from "../core/api.js";
import { el } from "../core/format.js";
import { locale, t } from "../core/i18n.js";
import { writeClipboard } from "../core/copy_link.js";

function apiOrigin() {
  return API_BASE_URL || window.location.origin;
}

function copyButton(text) {
  const btn = el("button", { class: "btn btn--ghost btn--sm", type: "button" }, t("Copy"));
  btn.addEventListener("click", async () => {
    let ok = false;
    try {
      ok = await writeClipboard(text());
    } catch {
      ok = false;
    }
    btn.textContent = ok ? t("Copied ✓") : t("Copy failed — select the text");
    window.setTimeout(() => { btn.textContent = t("Copy"); }, 2500);
  });
  return btn;
}

function codeBlock(text) {
  return el("div", { class: "credential-box" }, [el("code", { style: "white-space:pre-wrap;word-break:break-all;" }, text), copyButton(() => text)]);
}

function howTo(key) {
  const base = apiOrigin();
  const shown = key || "g16_…";
  const desktop = JSON.stringify({
    mcpServers: {
      garage16: { command: "npx", args: ["-y", "mcp-remote", `${base}/api/v1/llm/mcp`, "--header", `Authorization: Bearer ${shown}`] },
    },
  }, null, 2);
  return el("div", {}, [
    el("h4", {}, t("Claude (claude.ai, phone app, desktop)")),
    el("p", { class: "subtitle" }, t("Settings → Connectors → Add custom connector, name \"Garage16\", address:")),
    codeBlock(`${base}/api/v1/llm/mcp/k/${shown}`),
    el("p", { class: "subtitle" }, t("The key is part of this address — treat it like a password and do not share it.")),
    el("h4", {}, "Claude Code"),
    codeBlock(`claude mcp add --transport http garage16 ${base}/api/v1/llm/mcp --header "Authorization: Bearer ${shown}"`),
    el("h4", {}, t("Claude Desktop (configuration file)")),
    codeBlock(desktop),
    el("h4", {}, t("ChatGPT, scripts and other assistants")),
    el("p", { class: "subtitle" }, t("Plain HTTPS with the header \"Authorization: Bearer <key>\" — the same tools as REST endpoints:")),
    codeBlock(`curl -H "Authorization: Bearer ${shown}" ${base}/api/v1/llm/overview`),
    el("p", { class: "subtitle" }, t("Endpoints: /llm/overview, /llm/laps, /llm/laps/<id>, /llm/laps/<id>/telemetry, /llm/compare, /llm/setup, /llm/laps/<id>/session, /llm/leaderboard — under {0}/api/v1. Answers are small: pre-computed corner tables and deltas, set-up figures from every sample (tyres, dampers, ride height, balance per corner), telemetry as CSV on a grid of 1–20 m (at most 600 rows, optionally with the min/max of the raw samples).", [base])),
  ]);
}

export async function renderLlmCard(card, freshKey = null) {
  let state;
  let failed = null;
  try {
    state = await api.myLlm();
  } catch (err) {
    failed = err;
  }
  // the old content stays until the answer is there, so nothing jumps
  card.innerHTML = "";
  card.appendChild(el("h3", {}, t("AI assistants (LLM)")));
  card.appendChild(el("p", { class: "subtitle" },
    t("Let Claude, ChatGPT or another assistant read your laps, telemetry and comparisons — read-only, only what you can see here yourself.")));
  if (failed) {
    card.appendChild(el("div", { class: "notice notice--error" }, failed.message));
    return;
  }
  if (!state.allowed) {
    card.appendChild(el("div", { class: "empty-state" }, state.mode === "off"
      ? t("The LLM interface is switched off on this server.")
      : t("Not enabled for your account yet — an admin can switch it on.")));
    return;
  }

  const out = el("div", { "aria-live": "polite" });
  const when = (iso) => (iso ? new Date(iso).toLocaleString(locale()) : "—");
  const keysBox = el("div");
  state.keys.forEach((k) => {
    const btn = el("button", { class: "btn btn--ghost", "data-llm-key": String(k.id) }, t("Delete"));
    btn.addEventListener("click", async () => {
      if (!window.confirm(t("Delete the key \"{0}\"? Assistants using it lose access at once.", [k.name]))) return;
      btn.disabled = true;
      try {
        await api.revokeLlmKey(k.id);
        await renderLlmCard(card);
      } catch (err) {
        out.appendChild(el("div", { class: "notice notice--error" }, err.message));
        btn.disabled = false;
      }
    });
    keysBox.appendChild(el("div", { class: "card-row" }, [
      el("div", {}, [
        el("strong", {}, `${k.name} `), el("code", {}, `${k.prefix}…`),
        el("div", { class: "subtitle", style: "margin:2px 0 0;" }, t("Created {0} · last used {1}", [when(k.created_at), when(k.last_used_at)])),
      ]),
      btn,
    ]));
  });
  if (!state.keys.length) keysBox.appendChild(el("div", { class: "empty-state" }, t("No key yet.")));
  card.appendChild(keysBox);
  if (freshKey) {
    // right under the list: the new key (shown this once) and how to use it, filled in
    card.appendChild(el("div", { class: "notice" }, t("Your new key — copy it now, it is not shown again:")));
    card.appendChild(codeBlock(freshKey));
    card.appendChild(howTo(freshKey));
  }

  if (state.keys.length < state.max_keys) {
    const name = el("input", { type: "text", id: "llmKeyName", maxlength: "60", placeholder: t("e.g. Claude") });
    const create = el("button", { class: "btn" }, t("Create key"));
    create.addEventListener("click", async () => {
      create.disabled = true;
      out.innerHTML = "";
      try {
        const res = await api.createLlmKey(name.value.trim() || "LLM");
        await renderLlmCard(card, res.key);
      } catch (err) {
        out.appendChild(el("div", { class: "notice notice--error" }, err.message));
        create.disabled = false;
      }
    });
    card.appendChild(el("div", { class: "inline-form" }, [el("div", { class: "field" }, [el("label", { for: "llmKeyName" }, t("Name of the new key")), name]), create]));
  }
  card.appendChild(out);
  if (!freshKey) {
    const guide = el("details", { class: "fold" }, [el("summary", {}, t("How to connect an assistant"))]);
    guide.appendChild(howTo(null));
    card.appendChild(guide);
  }
}
