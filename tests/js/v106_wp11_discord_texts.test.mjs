// V1.0.6 WP-11 (A10, A11) — the /discord page, German.
//   * A10: the Teams page shows "Einladung: …" in German, so the guide must name that, not "invite: …"
//   * A11: the permissions fit a normal text channel; in a thread the bot would also need "Send Messages in Threads"
import assert from "node:assert/strict";
import fs from "node:fs";

const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf8");
const de = read("../../web/js/core/i18n/de.js");
const page = read("../../web/js/pages/discord.js");

const teamsLabel = de.match(/"invite: \{0\}": "([^"]+)"/)[1];
assert.equal(teamsLabel, "Einladung: {0}");
const guide = de.match(/"Find the code on the Teams page here on Garage16:[^\n]*": "([^\n]*)",\n/)[1];
assert.ok(guide.includes("„Einladung: …“") && !guide.includes("„invite: …“"), "German guide names the German label");

const sentence = "Use a normal text channel, not a thread: in a thread the bot would also need the permission Send Messages in Threads.";
assert.ok(page.includes(sentence), "the page says it");
assert.match(de, /"Use a normal text channel, not a thread: in a thread the bot would also need the permission Send Messages in Threads\.": "[^"]*Thread[^"]*",/);
console.log("V106_WP11_DISCORD_TEXTS-OK");
