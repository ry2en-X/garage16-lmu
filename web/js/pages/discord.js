// pages/discord.js — V1.0.6 WP-5: the Discord guide. Public. For someone who brings the Garage16 bot to
// their Discord server for the first time: invite it, connect a channel to a team (or to every
// Garage16 Best), connect your own account, ask for times, share a session report.
// Everything here describes what discord_bot/bot.py does (command names, parameters, replies, the
// Discord permissions the commands ask for). The invitation link is core/discord_bot.js.

import { el } from "../core/format.js";
import { t } from "../core/i18n.js";
import { store } from "../core/state.js";
import { DISCORD_BOT_INVITE_URL } from "../core/discord_bot.js";
import { writeClipboard } from "../core/copy_link.js";

function step(number, title, children) {
  return el("section", { class: "card setup-step", "data-step": String(number) }, [
    el("h2", {}, [el("span", { class: "setup-step__num" }, String(number)), title]),
    ...[].concat(children),
  ]);
}

const p = (text) => el("p", {}, text);
const list = (items) => el("ol", { class: "setup-list" }, items.map((i) => el("li", {}, i)));
const bullets = (items) => el("ul", { class: "setup-list" }, items.map((i) => el("li", {}, i)));

/** A command to copy: the text a person types in Discord, a Copy button, and what to fill in after it. */
function cmd(text, hint) {
  const button = el("button", { class: "btn btn--ghost btn--sm", type: "button", "data-copy": text }, t("Copy"));
  let timer = null;
  button.addEventListener("click", async () => {
    let ok = false;
    try {
      ok = await writeClipboard(text);
    } catch {
      ok = false;
    }
    button.textContent = ok ? t("Copied ✓") : t("Select and copy the command above");
    clearTimeout(timer);
    timer = setTimeout(() => { button.textContent = t("Copy"); }, ok ? 2000 : 6000);
  });
  return el("div", { class: "discord-cmd" }, [
    el("div", { class: "discord-cmd__line" }, [el("code", {}, text), button]),
    hint ? el("div", { class: "discord-cmd__hint" }, hint) : null,
  ]);
}

export async function renderDiscord(container) {
  container.appendChild(el("h1", {}, t("Garage16 in your Discord")));
  container.appendChild(el("p", { class: "subtitle" },
    t("Bring the Garage16 bot to your Discord server in a few minutes: it announces new team bests and Garage16 Bests, and answers /pb, /wr, /teambest and /leaderboard.")));
  container.appendChild(el("div", { class: "notice" }, [
    t("You need a Garage16 account and, for a team announcement channel, a team. You also need the right to manage the Discord server (to add the bot) and to manage its channels (to connect a channel). Looking for the Garage16 community server instead? Its link, if the operator set one, is in the footer of this page."),
  ]));

  container.appendChild(step(1, t("Add the bot to your server"), [
    p(t("Click the button, choose your Discord server in the list and confirm. You need the permission \"Manage Server\" there.")),
    el("div", { class: "inline-form setup-downloads" }, [
      el("a", { class: "btn", href: DISCORD_BOT_INVITE_URL, rel: "noopener noreferrer", target: "_blank", "data-discord": "invite" }, t("Add the bot to Discord")),
    ]),
    p(t("The bot needs three permissions. Check that it has them on your server:")),
    bullets([
      [el("strong", {}, t("View Channel")), " — ", t("it must see a channel to post in it.")],
      [el("strong", {}, t("Send Messages")), " — ", t("it posts the announcements and session reports.")],
      [el("strong", {}, t("Embed Links")), " — ", t("its posts are embeds (a card with title and lap time).")],
    ]),
    p(t("It does not read your messages and does not need to manage anything on your server. The slash commands work in every channel of the server; announcements are only posted where the bot may view and send messages. For a private channel, add the bot to that channel (Edit channel → Permissions → add the Garage16 bot and allow View Channel, Send Messages and Embed Links).")),
    p(t("Use a normal text channel, not a thread: in a thread the bot would also need the permission Send Messages in Threads.")),
    p(t("Type / in a channel: the Garage16 commands should appear in the list. If not, wait a minute and restart Discord.")),
  ]));

  container.appendChild(step(2, t("Announce your team's bests in a channel"), [
    p(t("Open the channel where the team's bests should appear and run:")),
    cmd("/link_team", t("then fill in invite_code: the invite code of your team")),
    list([
      t("Find the code on the Teams page here on Garage16: every team of yours shows \"invite: …\" next to its name."),
      t("Run the command in the Discord channel. The bot answers \"This channel now announces <team> team bests.\" The code can be typed in any case."),
      t("\"No team with that invite code.\" means the code is wrong — copy it again from the Teams page."),
    ]),
    p(t("Only people with the Discord permission \"Manage Channels\" see and can run /link_team, /link_global, /channels and /unlink_channel. Server admins can change that under Server Settings → Integrations.")),
    el("div", { class: "inline-form" }, [
      store.isSignedIn() ? el("a", { class: "btn btn--ghost", href: "/teams" }, t("Open the Teams page")) : el("a", { class: "btn btn--ghost", href: "/account" }, t("Sign in to see your invite code")),
    ]),
    p(t("From then on the channel gets a post when someone in the team sets a new team best on a track and car. A driver who improves several times in one session causes one post, usually sent five minutes after the last improvement (for example \"4 improvements this session\"). Personal bests are not posted — ask with /pb. The team owner can switch the posts off under Team settings (\"Post team-best records to Discord\").")),
  ]));

  container.appendChild(step(3, t("Optional: announce every Garage16 Best"), [
    p(t("A Garage16 Best is the fastest valid lap on this Garage16 for one track and car (not an official game record). To get a post in a channel whenever one is beaten, run there:")),
    cmd("/link_global"),
    p(t("The bot answers \"This channel now announces Garage16 Best records.\" The first lap ever driven on a track and car is not announced. A channel has one job: running /link_team or /link_global again in it switches it to the new one.")),
  ]));

  container.appendChild(step(4, t("See and remove connected channels"), [
    cmd("/channels"),
    p(t("Lists the channels of this Discord server that get announcements — for a team or for every Garage16 Best. A channel the bot can no longer see (deleted, or the bot lost access) is marked. Only you see the answer.")),
    cmd("/unlink_channel", t("optional: channel_id — leave it empty for the channel you are in")),
    p(t("Stops the announcements in this channel, or in another channel of this server if you give its ID (also one that no longer exists). Only you see the answer.")),
  ]));

  container.appendChild(step(5, t("Connect your own Garage16 account"), [
    p(t("/pb and /teambest need to know who you are. Once is enough:")),
    list([
      t("Sign in on Garage16 and open the Account page, card \"Link Discord\", and click \"Generate link code\"."),
      t("In a channel of your Discord server where the bot is, run the command below and paste the code it shows (it looks like ABCD-EFGH)."),
      t("The bot answers \"Linked to driver …\" — only you see the answer. The code works once and expires after 10 minutes."),
    ]),
    cmd("/link", t("then fill in code: the code from the Account page")),
    p(t("To disconnect your Discord account again, run /unlink (or use \"Unlink Discord\" on the Account page).")),
    cmd("/unlink"),
  ]));

  container.appendChild(step(6, t("Ask for times"), [
    p(t("These four commands take a track and a car. Start typing and pick one of the suggestions — the bot only suggests tracks and cars that have valid laps on Garage16, and the cars of the track you chose first. You can also type a part of a name in any case (\"sarthe\", \"963\"). If your text fits several tracks or cars, the bot lists them and asks you to pick one.")),
    bullets([
      [el("strong", {}, "/pb"), " — ", t("your personal best (needs step 5)")],
      [el("strong", {}, "/wr"), " — ", t("the Garage16 Best: the fastest valid lap of everyone, with the driver's name")],
      [el("strong", {}, "/teambest"), " — ", t("the best lap of your team, with the driver; optional team: if you are in several teams, give one team name (needs step 5)")],
      [el("strong", {}, "/leaderboard"), " — ", t("the fastest drivers, one lap each; optional limit: how many (1 to 20, default 5)")],
    ]),
    cmd("/pb"),
    cmd("/wr"),
    cmd("/teambest"),
    cmd("/leaderboard"),
    p(t("Only laps that count for the leaderboards are used, the same as on the website. The answer is posted in the channel for everyone to see; hints and errors are only shown to you.")),
  ]));

  container.appendChild(step(7, t("Share a session report with your team"), [
    p(t("After a session you can post its report in your team's Discord channel:")),
    list([
      t("Connect the channel to the team (step 2)."),
      t("Open your Dashboard, the card \"Last session\", and click \"Share in team Discord\"."),
      t("The bot posts the report within a few seconds. A session is shared once per team, and you can share at most five reports per hour. If the bot is offline for more than an hour, the report is dropped instead of appearing late."),
    ]),
    el("div", { class: "inline-form" }, [el("a", { class: "btn btn--ghost", href: "/dashboard" }, t("Dashboard"))]),
  ]));

  container.appendChild(el("h2", {}, t("If something does not work")));
  const problems = [
    [t("The commands do not show up when I type /"), t("Wait a minute and restart Discord. Check that the bot is on your server (member list) and that you used the button on this page.")],
    [t("I cannot see /link_team or /channels"), t("These commands need the Discord permission \"Manage Channels\". Ask a server admin, or let them allow the commands for your role under Server Settings → Integrations.")],
    [t("\"No team with that invite code.\""), t("Copy the code from the Teams page again. Every team has its own code.")],
    [t("Nothing is posted in the channel"), t("The bot needs View Channel, Send Messages and Embed Links in exactly that channel (private channels: add the bot). Run /channels: it marks channels the bot cannot see. Also check that the team's posts are switched on, and remember that a team best is usually posted five minutes after the last improvement.")],
    [t("\"Your Discord isn't linked yet\""), t("Connect your account first (step 5). Only you see this answer.")],
    [t("\"… fits several tracks\" or \"… fits several cars\""), t("Type a little more of the name or pick one of the suggestions.")],
    [t("\"No valid laps for … yet\""), t("There is no valid lap for this track and car on Garage16, or it is still being checked. Pick from the suggestions to be sure the name is right.")],
    [t("The bot does not react at all"), t("The bot is run by the operator of this Garage16. If it is offline, nothing is posted and the commands do not answer. Try again later or ask the operator.")],
  ];
  container.appendChild(el("div", { class: "card setup-faq" }, problems.map(([q, a]) =>
    el("div", { class: "card-row setup-faq__row" }, [el("strong", {}, q), el("span", {}, a)]))));
}
