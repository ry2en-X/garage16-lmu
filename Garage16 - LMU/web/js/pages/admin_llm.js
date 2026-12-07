// pages/admin_llm.js — V1.0.4: the admin's switches for the LLM interface (server/llm/access.py).
// Mode: off = nobody, selected = only the drivers switched on here (or in the Drivers tab),
// all = every driver with an account. Taking access away works at once; the keys stay.

import { api } from "../core/api.js";
import { el } from "../core/format.js";
import { t } from "../core/i18n.js";

const MODE_TEXT = {
  off: () => t("Off — nobody"),
  selected: () => t("Selected drivers only"),
  all: () => t("All drivers"),
};

export function llmToggle(token, driver, refresh, out) {
  const btn = el("button", { class: "btn btn--ghost", "data-llm": String(driver.driver_id) },
    driver.llm_access ? t("LLM: on") : t("LLM: off"));
  btn.title = t("May this driver use the LLM interface while the mode is \"Selected drivers only\"?");
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      await api.adminSetDriverLlm(token, driver.driver_id, !driver.llm_access);
      await refresh();
    } catch (err) {
      out.appendChild(el("div", { class: "notice notice--error" }, err.message));
      btn.disabled = false;
    }
  });
  return btn;
}

export async function renderLlmTab(token) {
  const wrap = el("div");
  wrap.appendChild(el("p", { class: "subtitle" },
    t("Drivers read their own data with a personal key in Claude, ChatGPT or another assistant (read-only: laps, telemetry, comparisons, stints). Keys are created on the Account page.")));
  const box = el("div");
  wrap.appendChild(box);

  async function refresh() {
    box.innerHTML = "";
    let state;
    try {
      state = await api.adminLlm(token);
    } catch (err) {
      box.appendChild(el("div", { class: "notice notice--error" }, err.message));
      return;
    }
    const card = el("div", { class: "card" }, [el("h2", {}, t("Who may use it"))]);
    state.modes.forEach((mode) => {
      const input = el("input", { type: "radio", name: "llmMode", value: mode, id: `llmMode_${mode}` });
      input.checked = state.mode === mode;
      input.addEventListener("change", async () => {
        try {
          await api.adminSetLlmMode(token, mode);
          await refresh();
        } catch (err) {
          box.appendChild(el("div", { class: "notice notice--error" }, err.message));
        }
      });
      card.appendChild(el("div", { class: "field field--inline" }, [input, el("label", { for: input.id }, MODE_TEXT[mode]())]));
    });
    box.appendChild(card);

    const list = el("div", { class: "card" }, [el("h2", {}, t("Selected drivers"))]);
    if (!state.selected.length) {
      list.appendChild(el("div", { class: "empty-state" }, t("Nobody yet — switch drivers on in the Drivers tab (\"LLM: off\").")));
    }
    state.selected.forEach((d) => {
      list.appendChild(el("div", { class: "card-row" }, [
        el("strong", {}, d.display_name),
        el("span", { class: "subtitle" }, t("{0} active keys", [String(d.keys)])),
        llmToggle(token, { driver_id: d.driver_id, llm_access: true }, refresh, box),
      ]));
    });
    box.appendChild(list);
  }

  await refresh();
  return wrap;
}
