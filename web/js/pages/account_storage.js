// pages/account_storage.js — V1.2.1: what your laps take up on the server, and deleting them for good (server/api/v1/my_storage.py).
// Two steps on purpose: first the server says exactly how many laps a choice means, then these laps, and only these, can be deleted.
import { apiRequest } from "../core/api.js";
import { el } from "../core/format.js";
import { locale, t } from "../core/i18n.js";
import { loadTrackNames, trackLabel } from "../core/tracks.js";

const PATH = "/api/v1/accounts/me/storage";
export const storageApi = {
  usage: () => apiRequest(PATH, { auth: true }),
  preview: (choice) => apiRequest(`${PATH}/preview`, { method: "POST", auth: true, body: choice }),
  remove: (choice) => apiRequest(`${PATH}/delete`, { method: "POST", auth: true, body: choice }),
};

const WARN_AT = 0.8;
const AGES = [0, 30, 90, 365];
const GROUPS = () => ({
  best: [t("Your best laps"), t("The fastest lap that counts, per track and car.")],
  reference: [t("Reference laps"), t("Laps you or others keep to compare with.")],
  counting: [t("Other laps that count"), t("Valid, but slower than your best on that track with that car.")],
  not_scored: [t("Not scored"), t("Left the track and was no best.")],
  review: [t("Waiting for review"), t("An admin still has to decide about these.")],
  invalid: [t("Invalid laps"), t("They do not count anywhere.")],
});

export function size(bytes) {
  const mb = bytes / 1024 ** 2;
  const show = (value, digits) => value.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
  if (mb >= 1024) return `${show(mb / 1024, 1)} GB`;
  return mb > 0 && mb < 10 ? `${show(mb, 1)} MB` : `${show(mb, 0)} MB`;
}

const laps = (count) => (count === 1 ? t("1 lap") : t("{0} laps", [count.toLocaleString(locale())]));
const day = (seconds) => new Date(seconds * 1000).toLocaleDateString(locale());
const notice = (kind, message) => el("div", { class: `notice notice--${kind}` }, message);

function table(head, rows) {
  return el("div", { class: "table-scroll" }, el("table", { class: "storage-table" }, [
    el("thead", {}, el("tr", {}, head.map((text, i) => el("th", { class: i ? "storage-table__number" : null }, text)))),
    el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((cell, i) => el("td", { class: i ? "storage-table__number" : null }, cell))))),
  ]));
}

function drawUsage(box, usage) {
  const share = usage.limit_bytes ? usage.used_bytes / usage.limit_bytes : null;
  const line = share === null ? t("{0} in {1}", [size(usage.used_bytes), laps(usage.laps)])
    : t("{0} of {1} used ({2} %), {3}", [size(usage.used_bytes), size(usage.limit_bytes), Math.round(share * 100), laps(usage.laps)]);
  const parts = [el("p", { class: "storage-line" }, line)];
  if (share !== null) {
    parts.push(el("div", { class: "storage-bar", role: "img", "aria-label": line },
      el("span", { style: `width:${Math.min(share * 100, 100).toFixed(1)}%` })));
    if (share >= 1) parts.push(notice("error", t("Your storage is full. New laps wait on your PC until you delete some here. None gets lost.")));
    else if (share >= WARN_AT) parts.push(notice("basic", t("Your storage is almost full. Once it is, new laps wait on your PC until you delete some here.")));
  }
  const names = GROUPS();
  parts.push(table([t("Laps"), t("Number"), t("Size")], usage.groups.filter((g) => g.laps).map((g) => [
    el("div", {}, [el("strong", {}, names[g.group][0]), el("div", { class: "account-meta" }, names[g.group][1])]),
    g.laps.toLocaleString(locale()), size(g.bytes)])));
  if (usage.tracks.length > 1) {
    parts.push(el("details", { class: "fold" }, [el("summary", {}, t("By track and car")), el("div", { class: "card" },
      table([t("Track and car"), t("Number"), t("Size")], usage.tracks.map((c) => [`${trackLabel(c.track_name)} · ${c.car_model}`, c.laps.toLocaleString(locale()), size(c.bytes)])))]));
  }
  box.replaceChildren(...parts);
}

/** { card, load }: `load()` asks the server and draws. */
export function createStorageCard() {
  const usageBox = el("div", { "aria-live": "polite" }, el("div", { class: "empty-state empty-state--loading account-loading" }, t("Loading …")));
  const names = GROUPS();
  const boxes = ["invalid", "not_scored", "counting"].map((group) => {
    const input = el("input", { type: "checkbox", value: group });
    input.checked = group === "invalid";
    return { group, input, row: el("label", { class: "check-row" }, [input, el("span", {}, names[group][0])]) };
  });
  const where = el("select", { id: "storageWhere" });
  const age = el("select", { id: "storageAge" }, AGES.map((days) => el("option", { value: String(days) }, days ? t("Older than {0} days", [days]) : t("Of any age"))));
  const show = el("button", { type: "submit", class: "btn btn--ghost" }, t("Show what would be deleted"));
  const answer = el("div", { "aria-live": "polite" });
  let combos = [];

  const choice = () => {
    const combo = combos[Number(where.value) - 1];
    return {
      groups: boxes.filter((b) => b.input.checked).map((b) => b.group), older_than_days: Number(age.value) || null,
      track_name: combo ? combo.track_name : null, car_model: combo ? combo.car_model : null,
    };
  };

  async function load() {
    try {
      const usage = await storageApi.usage();
      if (usage.tracks.length) await loadTrackNames();
      drawUsage(usageBox, usage);
      const before = combos[Number(where.value) - 1];
      combos = usage.tracks;
      where.replaceChildren(el("option", { value: "0" }, t("All tracks and cars")),
        ...combos.map((c, i) => el("option", { value: String(i + 1) }, `${trackLabel(c.track_name)} · ${c.car_model}`)));
      const again = before ? combos.findIndex((c) => c.track_name === before.track_name && c.car_model === before.car_model) : -1;
      where.value = String(again + 1);
    } catch (err) {
      usageBox.replaceChildren(notice("error", err.message));
    }
  }

  async function remove(wanted, found) {
    if (!window.confirm(t("Delete {0} ({1}) for good? There is no undo.", [laps(found.laps), size(found.bytes)]))) return;
    const button = answer.querySelector("button");
    button.disabled = true;
    show.disabled = true;
    try {
      const done = await storageApi.remove({ ...wanted, laps: found.laps, up_to_id: found.up_to_id, selection: found.selection });
      answer.replaceChildren(notice("success", t("{0} deleted, {1} are free again.", [laps(done.laps), size(done.bytes)])));
    } catch (err) {
      answer.replaceChildren(notice("error", err.code === "LAPS_CHANGED" ? t("Your laps have changed in the meantime. Nothing was deleted, please look again.") : err.message));
    } finally {
      show.disabled = false;
    }
    await load();
  }

  async function ask() {
    const wanted = choice();
    if (!wanted.groups.length) {
      answer.replaceChildren(notice("basic", t("Choose at least one kind of laps.")));
      return;
    }
    show.disabled = true;
    try {
      const found = await storageApi.preview(wanted);
      if (!found.laps) {
        answer.replaceChildren(notice("basic", t("No laps match this choice.")));
        return;
      }
      const button = el("button", { type: "button", class: "btn btn--danger", onclick: () => remove(wanted, found) }, t("Delete {0} for good", [laps(found.laps)]));
      answer.replaceChildren(el("div", { class: "notice notice--basic" }, [
        el("p", {}, el("strong", {}, day(found.first) === day(found.last) ? t("{0}, {1}, driven on {2}", [laps(found.laps), size(found.bytes), day(found.first)])
          : t("{0}, {1}, driven between {2} and {3}", [laps(found.laps), size(found.bytes), day(found.first), day(found.last)]))),
        el("p", {}, t("They disappear from your lists, sessions and analyses, with their telemetry. Your best laps, reference laps and laps waiting for review stay.")),
        button,
      ]));
    } catch (err) {
      answer.replaceChildren(notice("error", err.message));
    } finally {
      show.disabled = false;
    }
  }

  const form = el("form", { novalidate: "novalidate", class: "storage-form", onSubmit: (e) => { e.preventDefault(); ask(); } }, [
    el("fieldset", { class: "storage-form__what" }, [el("legend", {}, t("Which laps?")), ...boxes.map((b) => b.row)]),
    el("div", { class: "field" }, [el("label", { for: "storageWhere" }, t("Track and car")), where]),
    el("div", { class: "field" }, [el("label", { for: "storageAge" }, t("Age")), age]),
    show,
  ]);
  // another choice: what stood there before is no longer what would be deleted
  form.addEventListener("change", () => answer.replaceChildren());
  const card = el("div", { class: "card" }, [
    el("p", { class: "subtitle" }, t("Every uploaded lap keeps its telemetry on the server. Here you see what takes the space and can delete laps you no longer need.")),
    usageBox, el("h3", { class: "storage-free" }, t("Free up space")), form, answer,
  ]);
  return { card, load };
}
