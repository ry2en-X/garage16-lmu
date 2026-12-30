// pages/admin_versions.js — V1.0.6 WP-2: which client version does each driver (and each connected PC)
// upload with? Parts of the Admin → Drivers tab, kept out of admin.js. The state is always also in
// words ("outdated", "below minimum"), never colour alone. Statuses come from the server
// (server/accounts/client_versions.py), which compares versions numerically.

import { el, formatDate } from "../core/format.js";
import { t } from "../core/i18n.js";

const CLASS = { current: "tag--valid", behind: "tag--version-behind", below_min: "tag--version-min", unknown: "" };

export function versionLabel(version, status) {
  if (!version) return t("unknown");
  if (status === "below_min") return t("{0} · below minimum", [version]);
  if (status === "behind") return t("{0} · outdated", [version]);
  return t("{0} · up to date", [version]);
}

export function versionTag(version, status) {
  return el("span", { class: `tag ${CLASS[status] || ""}`.trim(), "data-version-status": status || "unknown" }, versionLabel(version, status));
}

export function isOutdated(d) {
  return d.version_status === "behind" || d.version_status === "below_min";
}

// The line under a driver's name: version + last upload, and one line per connected PC.
export function driverVersionLines(d) {
  const lines = [
    el("div", { class: "version-line" }, [
      el("span", { class: "version-line__label" }, t("Client version")),
      versionTag(d.client_version, d.version_status),
      el("span", { class: "version-line__meta" }, `${t("Last upload")}: ${d.last_upload_at ? formatDate(d.last_upload_at) : t("none yet")}`),
    ]),
  ];
  const devices = d.devices || [];
  if (devices.length) {
    lines.push(el("div", { class: "version-devices" }, devices.map((dev) =>
      el("div", { class: "version-line" }, [
        el("span", { class: "version-line__label" }, dev.name),
        versionTag(dev.client_version, dev.version_status),
        el("span", { class: "version-line__meta" }, [
          `${t("last seen {0}", [dev.last_used_at ? formatDate(dev.last_used_at) : "—"])} · `,
          `${t("Last upload")}: ${dev.last_upload_at ? formatDate(dev.last_upload_at) : t("none yet")}`,
        ].join("")),
      ]))));
  }
  return lines;
}

// V1.2.1: where the newest version comes from, and a line in .env that keeps it old
function latestSource(s) {
  if (s.latest_client_problem === "old") return el("div", { class: "notice notice--error" }, t("GARAGE16_LATEST_CLIENT_VERSION in .env names {0}, an older client than this server knows. Drivers are not told about updates. Remove the line and restart the server.", [s.latest_client_version]));
  if (s.latest_client_problem) return el("div", { class: "notice notice--error" }, t("GARAGE16_LATEST_CLIENT_VERSION in .env is not a version. Remove the line and restart the server."));
  const from = { setting: t("set in .env"), github: t("newest release on GitHub"), server: t("built into this server") }[s.latest_client_source];
  return from ? el("div", {}, t("Latest version {0}: {1}.", [s.latest_client_version, from])) : null;      // an older server does not say
}

// "Who would be locked out?" — counts only drivers with a known version; unknown ones are named apart.
export function lockoutSummary(s) {
  if (!s) return null;
  return el("div", { class: "notice version-summary" }, [
    el("div", {}, t("Raising the minimum version locks out drivers whose last upload used an older client (only drivers with a known version are counted).")),
    el("div", {}, t("Current minimum {0}: {1} driver(s) locked out.", [s.min_client_version, s.locked_out_by_current_minimum])),
    el("div", {}, t("Latest version {0} as minimum: {1} driver(s) locked out.", [s.latest_client_version, s.locked_out_by_latest_as_minimum])),
    latestSource(s),
    el("div", {}, t("Version unknown: {0} of {1} driver(s).", [s.drivers_unknown, s.drivers_total])),
  ]);
}
