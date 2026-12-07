// core/footer.js — V1.0.4: the footer under every page (index.html #siteFooter): the legal pages,
// download and setup guide, the client's GitHub releases, the Discord server (when the operator set
// GARAGE16_DISCORD_INVITE_URL) and the server's version — drivers can name it when reporting a problem.
// The links come from GET /api/v1/public/stats; without an answer the static links still show.

import { api } from "./api.js";
import { el } from "./format.js";
import { t } from "./i18n.js";

let info = null;

function links() {
  const out = [
    el("a", { href: "/impressum" }, t("Legal notice")),
    el("a", { href: "/datenschutz" }, t("Privacy")),
    el("a", { href: "/terms" }, t("Terms of use")),
    el("a", { href: "/download" }, t("Download")),
    el("a", { href: "/setup" }, t("Setup guide")),
  ];
  const external = info && info.links ? info.links : {};
  if (external.releases) out.push(el("a", { href: external.releases, rel: "noopener", target: "_blank", "data-external": "releases" }, t("GitHub releases")));
  if (external.discord) out.push(el("a", { href: external.discord, rel: "noopener", target: "_blank", "data-external": "discord" }, "Discord"));
  return out;
}

export function renderFooter(node = document.getElementById("siteFooter")) {
  if (!node) return;
  node.innerHTML = "";
  for (const link of links()) node.appendChild(link);
  if (info && info.server_version) node.appendChild(el("span", { class: "site-footer__version" }, t("Server {0}", [info.server_version])));
  node.appendChild(el("span", {}, t("Garage16 is a private hobby project and not affiliated with Studio 397 or Le Mans Ultimate.")));
}

export async function startFooter(node = document.getElementById("siteFooter")) {
  renderFooter(node);
  try {
    info = await api.publicStats();
    renderFooter(node);
  } catch {
    // the static links are enough
  }
  return info;
}

export function siteInfo() {
  return info;
}
