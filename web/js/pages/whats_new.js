// pages/whats_new.js — every update in a driver's words, as a timeline (V1.1; V1.1.1: all versions since 0.9.0). Public.
// The texts: core/whats_new_data.js (the newest versions) and core/whats_new_older.js. /whats-new#1.1.0 opens that version.
import { el } from "../core/format.js";
import { getLanguage, locale, t } from "../core/i18n.js";
import { WHATS_NEW } from "../core/whats_new_data.js";
import { WHATS_NEW_OLDER } from "../core/whats_new_older.js";

const KINDS = () => [["new", t("New")], ["better", t("Better")], ["fixed", t("Fixed")]];

function dateText(day) {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

function versionNode(release, open) {
  const lang = getLanguage();
  const groups = KINDS().map(([kind, label]) => {
    const points = release.points.filter((p) => p.kind === kind);
    return points.length ? el("div", { class: "update__group" }, [
      el("h4", { class: "update__kind" }, label),
      el("ul", { class: "update__points" }, points.map((p) => el("li", {}, p[lang]))),
    ]) : null;
  });
  return el("details", { class: "update", id: release.version, ...(open ? { open: "" } : {}) }, [
    el("summary", { class: "update__head" }, [
      el("h3", { class: "update__name" }, [
        el("span", { class: "update__version" }, release.version), " ",
        el("span", { class: "update__title" }, release.title[lang]),
      ]),
      release.date ? el("time", { class: "update__date", datetime: release.date }, dateText(release.date)) : null,
    ]),
    el("div", { class: "update__body" }, groups),
  ]);
}

export async function renderWhatsNew(container) {
  const releases = [...WHATS_NEW, ...WHATS_NEW_OLDER];
  const page = el("div", { class: "updates" });
  let series = null;
  let list = null;
  for (const release of releases) {
    const name = release.version.split(".").slice(0, 2).join(".");
    if (name !== series) {
      series = name;
      list = el("div", { class: "updates__list" });
      page.append(el("h2", { class: "updates__series" }, t("Version {0}", [name])), list);
    }
    list.appendChild(versionNode(release, release === releases[0]));
  }
  container.append(
    el("h1", {}, t("What's new")),
    el("p", { class: "subtitle" }, t("Every update of Garage16, newest first.")),
    page,
  );
  const wanted = document.getElementById(window.location.hash.slice(1));
  if (wanted && wanted.classList.contains("update")) {
    wanted.open = true;
    if (wanted.scrollIntoView) wanted.scrollIntoView();
  }
}
