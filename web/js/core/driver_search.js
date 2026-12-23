// core/driver_search.js — V1.0.9: the one driver search of the website: the box in the menu, the page "Drivers",
// inviting to a team and comparing laps all use it. Only for signed-in drivers (the server insists).
//
//   createDriverSearch({ id, label, onPick, onSubmit })  a combobox: suggestions from two letters, arrows /
//       Enter / Escape or a tap; onPick(hit) with a suggestion, onSubmit(text) for Enter without one
//   liveSearch(input, run)   only the wait-until-typing-stops and drop-old-answers part (the page "Drivers")
//   driverDetail(hit)        "Team · last driven track" of a suggestion or a row

import { api } from "./api.js";
import { el } from "./format.js";
import { t } from "./i18n.js";
import { trackLabel } from "./tracks.js";

export const MIN_LETTERS = 2;
export const DEBOUNCE_MS = 250;
export const SUGGESTIONS = 10;

export function driverDetail(hit) {
  const teams = (hit.teams || []).map((team) => team.name).join(", ");
  const track = hit.last_track ? trackLabel(hit.last_track, hit.last_track_display) : "";
  return [teams, track].filter(Boolean).join(" · ");
}

// Calls run(text, isCurrent) once typing has stopped. isCurrent() says whether that text is still what is wanted:
// an answer that arrives after the next key stroke is thrown away. run.now(text) skips the wait; cancel() drops all.
export function liveSearch(input, run, wait = DEBOUNCE_MS) {
  let timer = null;
  let seq = 0;
  const cancel = () => {
    clearTimeout(timer);
    seq += 1;
  };
  const now = () => {
    cancel();
    const mine = seq;
    return run(input.value.trim(), () => mine === seq);
  };
  input.addEventListener("input", () => {
    cancel();
    timer = setTimeout(now, wait);
  });
  return { cancel, now };
}

let counter = 0;

export function createDriverSearch({ id, label, placeholder, hideLabel = false, onPick, onSubmit } = {}) {
  counter += 1;
  const inputId = id || `driverSearch${counter}`;
  const listId = `${inputId}-list`;
  const input = el("input", {
    id: inputId, type: "search", role: "combobox", autocomplete: "off", autocapitalize: "off", spellcheck: "false",
    maxlength: "60", "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": listId,
    placeholder: placeholder || t("Name of a driver"),
  });
  const list = el("ul", { class: "driver-search__list", id: listId, role: "listbox", "aria-label": t("Drivers"), hidden: "" });
  const status = el("div", { class: "driver-search__status", role: "status", hidden: "" });
  const root = el("div", { class: "field driver-search" }, [
    el("label", { for: inputId, class: hideLabel ? "visually-hidden" : null }, label || t("Driver")),
    input,
    el("div", { class: "driver-search__popup" }, [list, status]),
  ]);

  let hits = [];
  let active = -1;

  const setActive = (index) => {
    active = index;
    [...list.children].forEach((option, i) => option.setAttribute("aria-selected", i === index ? "true" : "false"));
    if (index < 0) input.removeAttribute("aria-activedescendant");
    else {
      input.setAttribute("aria-activedescendant", list.children[index].id);
      if (list.children[index].scrollIntoView) list.children[index].scrollIntoView({ block: "nearest" });
    }
  };
  const isOpen = () => !list.hidden;
  const hide = () => {
    list.hidden = true;
    status.hidden = true;
    input.setAttribute("aria-expanded", "false");
    setActive(-1);
  };
  const say = (text) => {
    hits = [];
    list.replaceChildren();
    hide();
    status.textContent = text;
    status.hidden = false;
  };
  const pick = (hit) => {
    live.cancel();
    hide();
    input.value = hit.display_name;
    if (onPick) onPick(hit);
  };
  const show = () => {
    status.hidden = true;
    list.replaceChildren(...hits.map((hit, i) => {
      const detail = driverDetail(hit);
      const option = el("li", { id: `${listId}-${i}`, class: "driver-search__option", role: "option", "aria-selected": "false" }, [
        el("span", { class: "driver-search__name" }, hit.display_name),
        detail ? el("span", { class: "driver-search__detail" }, detail) : null,
      ]);
      option.addEventListener("mousedown", (event) => event.preventDefault());   // the input keeps the focus
      option.addEventListener("click", () => pick(hit));
      return option;
    }));
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    setActive(-1);
  };

  const live = liveSearch(input, async (text, isCurrent) => {
    if (text.length < MIN_LETTERS) return;
    try {
      const answer = await api.searchDrivers(text, { limit: SUGGESTIONS });
      if (!isCurrent()) return;
      hits = answer.results || [];
      if (hits.length) show();
      else say(t("No driver found."));
    } catch (err) {
      if (isCurrent()) say(err.message);
    }
  });

  input.addEventListener("input", () => { hide(); });
  input.addEventListener("blur", () => { live.cancel(); hide(); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!isOpen()) {
        if (hits.length && input.value.trim().length >= MIN_LETTERS) show();
        else live.now();
        return;
      }
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive(active < 0 ? (step > 0 ? 0 : hits.length - 1) : (active + step + hits.length) % hits.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (isOpen() && active >= 0) pick(hits[active]);
      else {
        live.cancel();
        hide();
        if (onSubmit && input.value.trim()) onSubmit(input.value.trim());
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      live.cancel();
      if (isOpen() || !status.hidden) hide();
      else input.value = "";
    }
  });

  return { root, input, clear: () => { live.cancel(); input.value = ""; hits = []; hide(); } };
}
