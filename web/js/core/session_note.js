// core/session_note.js — V1.0.5 WP-G: the set-up diary note of one session, shown compactly and
// (for the driver's own sessions) editable in place.
//
//   sessionNoteBox({ lapId, note, editable, onChange })
//     lapId     any lap of the session (the server finds the session; it does not change when laps are added)
//     note      { setup_name, text } | null, when the page already has it (the training history does);
//               undefined = the box asks the server (GET /stints/session-note) by itself
//     editable  true for your own session. Without it the box only shows the note (and nothing at all when empty).
//     onChange  (note | null) after saving / deleting
//   Returns an element at once; it fills itself.
//
//   noteSummary(note) — one line "Name — text" for tooltips and lists.
import { el } from "./format.js";
import { t } from "./i18n.js";
import { trainingApi } from "./training_api.js";

const NAME_MAX = 80;
const TEXT_MAX = 2000;
const SHORT = 140;

export function noteSummary(note) {
  if (!note) return "";
  return [note.setup_name, note.text].filter(Boolean).join(" — ");
}

const shorten = (text, n) => (text.length > n ? `${text.slice(0, n - 1)}…` : text);

export function sessionNoteBox({ lapId, note, editable = false, onChange } = {}) {
  const box = el("div", { class: "session-note" });
  let current = note === undefined ? undefined : note;
  let expanded = false;

  function show() {
    box.innerHTML = "";
    if (!current) {
      if (editable) box.appendChild(el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: edit }, t("Add set-up note")));
      return;
    }
    const long = (current.text || "").length > SHORT;
    box.appendChild(el("div", { class: "session-note__head" }, [
      current.setup_name ? el("strong", { class: "session-note__name" }, current.setup_name) : null,
      editable ? el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: edit }, t("Edit")) : null,
    ]));
    if (current.text) {
      const body = el("div", { class: "session-note__text" }, expanded || !long ? current.text : shorten(current.text, SHORT));
      box.appendChild(body);
      if (long) {
        box.appendChild(el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: () => { expanded = !expanded; show(); } },
          expanded ? t("Show less") : t("Show more")));
      }
    }
  }

  function edit() {
    box.innerHTML = "";
    const name = el("input", { type: "text", maxlength: String(NAME_MAX), placeholder: t("Set-up name, e.g. Low wing / hard tyres"), "aria-label": t("Set-up name") });
    const text = el("textarea", { rows: "4", maxlength: String(TEXT_MAX), placeholder: t("What did you change? How did the car feel?"), "aria-label": t("Note") });
    name.value = (current && current.setup_name) || "";
    text.value = (current && current.text) || "";
    const error = el("div", { class: "notice notice--error", hidden: "" });
    const counter = el("span", { class: "subtitle" }, "");
    const count = () => { counter.textContent = `${text.value.length} / ${TEXT_MAX}`; };
    text.addEventListener("input", count);
    count();
    const save = el("button", { type: "button", class: "btn btn--sm" }, t("Save"));
    save.addEventListener("click", async () => {
      save.disabled = true;
      error.hidden = true;
      try {
        const res = await trainingApi.saveSessionNote(lapId, name.value.trim(), text.value.trim());
        current = res.note;
        if (onChange) onChange(current);
        show();
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
        save.disabled = false;
      }
    });
    const actions = [save, el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: show }, t("Cancel"))];
    if (current) {
      actions.push(el("button", {
        type: "button", class: "btn btn--ghost btn--sm",
        onclick: async () => {
          try {
            await trainingApi.deleteSessionNote(lapId);
            current = null;
            if (onChange) onChange(null);
            show();
          } catch (err) {
            error.textContent = err.message;
            error.hidden = false;
          }
        },
      }, t("Delete")));
    }
    box.append(name, text, counter, error, el("div", { class: "inline-form" }, actions));
    name.focus();
  }

  if (current === undefined) {
    trainingApi.sessionNote(lapId).then((res) => {
      current = res.note;
      editable = editable && res.own;
      show();
    }).catch(() => { current = null; show(); });
  } else {
    show();
  }
  return box;
}
