// V1.0.6 WP-5 — the Discord guide (/discord): one invitation link in one place, the steps with copyable
// commands, and the links to it from the Teams page, the setup guide and the footer (clearly apart
// from the footer's link to the Discord SERVER).
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = fileURLToPath(new URL("../../web/js/", import.meta.url));       // not .pathname: the folder may contain spaces
const dom = new JSDOM(`<!doctype html><body><main id="app"></main><footer id="siteFooter"></footer></body>`, { url: "http://localhost/discord" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.sessionStorage = dom.window.sessionStorage;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
dom.window.GARAGE16_API_BASE_URL = "";
dom.window.localStorage.setItem("garage16_language", "en");
globalThis.fetch = async (url) => {
  const p = new URL(url, "http://x").pathname;
  const json = (body) => ({ ok: true, status: 200, statusText: "OK", json: async () => body, text: async () => JSON.stringify(body) });
  if (p === "/api/v1/teams/mine") return json([]);
  if (p === "/api/v1/invitations/mine") return json([]);
  if (p === "/api/v1/health") return json({ status: "ok" });
  return json({});
};

// ---- the invitation link: exactly one place in the code, only the three needed permissions
const { DISCORD_BOT_INVITE_URL } = await import("../../web/js/core/discord_bot.js");
const url = new URL(DISCORD_BOT_INVITE_URL);
assert.equal(url.origin + url.pathname, "https://discord.com/oauth2/authorize");
assert.equal(url.searchParams.get("client_id"), "1553075955101208596");
assert.equal(url.searchParams.get("permissions"), "19456");
assert.equal(19456, 1024 + 2048 + 16384, "View Channel + Send Messages + Embed Links");
assert.equal(url.searchParams.get("scope"), "bot applications.commands");
const files = [];
(function walk(dir) {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) walk(full);
    else if (name.endsWith(".js")) files.push(full);
  }
})(root);
const holders = files.filter((f) => /oauth2\/authorize/.test(readFileSync(f, "utf-8")));
assert.deepEqual(holders.map((f) => f.slice(root.length)), ["core/discord_bot.js"], "the invitation link is written down in one file");

// ---- the page
const { renderDiscord } = await import("../../web/js/pages/discord.js");
const app = document.getElementById("app");
await renderDiscord(app);
const invite = app.querySelector('a[data-discord="invite"]');
assert.equal(invite.getAttribute("href"), DISCORD_BOT_INVITE_URL);
assert.equal(invite.getAttribute("target"), "_blank");
const body = app.textContent;
for (const phrase of ["Garage16 in your Discord", "View Channel", "Send Messages", "Embed Links", "/link_team", "/link_global", "/channels",
  "/unlink_channel", "/link", "/unlink", "/pb", "/wr", "/teambest", "/leaderboard", "invite_code", "Share in team Discord", "If something does not work"]) {
  assert.ok(body.includes(phrase), `the guide mentions ${phrase}`);
}
assert.ok(!/world record/i.test(body), "never a world record");
assert.equal(app.querySelectorAll("section[data-step]").length, 7);
for (const name of ["/link_team", "/link_global", "/channels", "/unlink_channel", "/link", "/unlink", "/pb", "/wr", "/teambest", "/leaderboard"]) {
  assert.ok(app.querySelector(`[data-copy="${name}"]`), `a copy button for ${name}`);
}

// the copy button writes the command to the clipboard
let copied = null;
Object.defineProperty(dom.window, "isSecureContext", { value: true, configurable: true });
Object.defineProperty(globalThis.navigator, "clipboard", { value: { writeText: async (text) => { copied = text; } }, configurable: true });
const button = app.querySelector('[data-copy="/link_team"]');
button.click();
await new Promise((r) => setTimeout(r, 10));
assert.equal(copied, "/link_team");
assert.equal(button.textContent, "Copied ✓");

// ---- the way in: Teams page, setup guide, footer
const { renderTeams } = await import("../../web/js/pages/teams.js");
const { store } = await import("../../web/js/core/state.js");
store.isSignedIn = () => true;
const teams = document.createElement("div");
document.body.appendChild(teams);
await renderTeams(teams);
const teamsLink = teams.querySelector('[data-discord-hint] a[href="/discord"]');
assert.ok(teamsLink, "the Teams page links to the guide");
assert.ok(teams.querySelector("[data-discord-hint]").textContent.includes("/link_team"), "with a sentence on how to connect Discord");

const { renderSetup } = await import("../../web/js/pages/setup.js");
const setup = document.createElement("div");
document.body.appendChild(setup);
await renderSetup(setup);
assert.ok(setup.querySelector('[data-discord-hint] a[href="/discord"]'), "the setup guide links to the guide");

const { renderFooter, startFooter } = await import("../../web/js/core/footer.js");
const footer = document.getElementById("siteFooter");
renderFooter(footer);
const guide = footer.querySelector('a[href="/discord"]');
assert.ok(guide && guide.textContent === "Discord bot guide");
assert.equal(footer.querySelector('[data-external="discord"]'), null, "no server link without an invite set");
dom.window.document.head.innerHTML = `<meta name="garage16-version" content="1.0.6"><meta name="garage16-links" content="{&quot;releases&quot;:null,&quot;discord&quot;:&quot;https://discord.gg/abc&quot;}">`;
await startFooter(footer);
const server = footer.querySelector('[data-external="discord"]');
assert.equal(server.getAttribute("href"), "https://discord.gg/abc");
assert.equal(server.textContent, "Discord server");
assert.notEqual(server.textContent, guide.textContent, "server link and guide link read differently");
assert.equal(footer.querySelector('a[href="/discord"]').getAttribute("target"), null, "the guide opens in the page, the server in a new tab");

// ---- the route
const { matchRoute } = await import("../../web/js/core/routes.js");
const match = matchRoute("/discord");
assert.equal(match.route.name, "discord");
assert.equal(match.route.title(), "Discord guide");
console.log("V106_WP5_DISCORD-OK");
