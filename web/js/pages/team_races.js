// pages/team_races.js — V1.2.1.1: a race with driver changes as one race, and one's own stints recorded apart as one.
//
//   /team-races        the races of your teams and your own
//   /team-races/12     one of them: who drove when, then the sections of the Stint Analyzer over all of it
//   raceBox()          the button of a session of yours (pages/stints.js): make a race from it, or give it into one
//
// What belongs together is decided on the server (server/analysis/team_races.py): a driver gives only his own sessions, and
// what cannot have been the same car is refused. This page only says so.

import { api } from "../core/api.js";
import { el, formatDate } from "../core/format.js";
import { t, tp } from "../core/i18n.js";
import { link } from "../core/link.js";
import { loadError } from "../core/load_error.js";
import { navigate, routeQuery, setTitle } from "../core/router.js";
import { store } from "../core/state.js";
import { loadTrackNames, trackLabel } from "../core/tracks.js";
import { card, dash, dateOf, duration, f, lapTime, note, table } from "../stints/ui.js";
import { renderSignInPrompt } from "./auth.js";
import { isRace, showSession } from "./stints.js";

// why a session was refused, in the visitor's language (codes of server/api/v1/team_races.py)
const REFUSED = () => ({
  other_server: t("This session was driven on another game server."),
  other_car: t("This was another car: LMU gave it another place in the race, even if model and livery are the same."),
  other_race: t("This session was not driven in this race: its clock started at another time."),
  simultaneous: t("Somebody else was driving the car of this race at the same moment. So this was another car."),
  recorded_twice: t("These laps are in the race already, recorded by somebody else in the same car."),
  other_combination: t("Track, car or kind of session are not those of this race."),
  already_in: t("This session is part of the race already."),
  no_laps: t("This session has no laps that fit."),
});

export const refusalText = (err) => REFUSED()[err.code] || err.message;

const LEFT_OUT = () => ({
  other_car: (n) => tp("{0} lap in another car", "{0} laps in another car", n),
  simultaneous: (n) => tp("{0} lap while somebody else was driving", "{0} laps while somebody else was driving", n),
  recorded_twice: (n) => tp("{0} lap recorded twice", "{0} laps recorded twice", n),
  other_race: (n) => tp("{0} lap of another race", "{0} laps of another race", n),
  other_server: (n) => tp("{0} lap on another server", "{0} laps on another server", n),
  unknown: (n) => tp("{0} lap without proof, give it in on its own", "{0} laps without proof, give them in on their own", n),
});

export function leftOutText(left) {
  const words = LEFT_OUT();
  return Object.entries(left || {}).filter(([why]) => words[why]).map(([why, n]) => words[why](n)).join(", ");
}

const problem = (err) => el("div", { class: "notice notice--error", role: "alert" }, refusalText(err));

export async function renderTeamRaces(container) {
  loadTrackNames();
  container.classList.add("panel--wide");
  if (!store.isSignedIn()) {
    renderSignInPrompt(container, t("Sign in to see your races."));
    return;
  }
  const id = routeQuery().get("id");
  if (id) await renderRace(container, id);
  else await renderList(container);
}

async function renderList(container) {
  container.appendChild(el("h1", {}, t("Team races")));
  container.appendChild(el("p", { class: "subtitle" }, t("A race with driver changes as one race: every driver's stints, one car. Or two of your own stints that were recorded apart.")));
  const slot = el("div", {}, el("div", { class: "notice" }, t("Loading …")));
  container.appendChild(slot);
  let races;
  try {
    ({ races } = await api.teamRaces());
  } catch (err) {
    slot.replaceChildren(loadError(err));
    return;
  }
  const how = note(t("Open one of your sessions in the Stint Analyzer and choose \"Team race / join stints\" there."));
  if (!races.length) {
    slot.replaceChildren(el("div", { class: "empty-state" }, [el("p", {}, t("No races yet.")), how, el("a", { class: "btn", href: link.stints() }, t("To your sessions"))]));
    return;
  }
  slot.replaceChildren(how, el("div", { class: "card" }, races.map((race) => el("div", { class: "card-row", "data-race": String(race.id) }, [
    el("div", {}, [
      el("a", { href: link.teamRace(race.id) }, el("strong", {}, race.name)),
      el("div", { class: "subtitle" }, `${trackLabel(race.track_name)} · ${race.car_model} · ${formatDate(new Date(race.started * 1000).toISOString())}`),
      el("div", { class: "subtitle" }, race.drivers.filter(Boolean).join(", ")),
    ]),
    el("div", { class: "team-race__tags" }, [
      race.waiting ? el("span", { class: "tag tag--basic" }, tp("{0} session waits", "{0} sessions wait", race.waiting)) : null,
      el("span", { class: race.team ? "tag tag--team" : "tag" }, race.team ? race.team.name : t("only you")),
    ]),
  ]))));
}

async function renderRace(container, id) {
  const status = el("div", { class: "notice" }, t("Loading …"));
  container.appendChild(status);
  let data;
  try {
    data = await api.teamRace(id);
  } catch (err) {
    status.replaceWith(el("h1", {}, t("Team races")), loadError(err));
    return;
  }
  status.remove();
  const { race } = data;
  setTitle(race.name);
  const out = el("div", { "aria-live": "polite" });
  const reload = () => { container.replaceChildren(); return renderRace(container, id); };
  const act = (fn, after = reload) => async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    out.replaceChildren();
    try {
      await fn();
      await after();
    } catch (err) {
      out.replaceChildren(problem(err));
      button.disabled = false;
    }
  };
  container.append(
    el("h1", {}, race.name),
    el("p", { class: "subtitle" }, [`${trackLabel(race.track_name)} · ${race.car_model} · ${dateOf(race.started)}`, race.team ? ` · ${race.team.name}` : ""]),
    el("div", { class: "inline-form" }, [
      el("a", { class: "btn btn--ghost", href: link.teamRaces() }, t("← All races")),
      race.may_delete ? el("button", { type: "button", class: "btn btn--ghost", "data-delete-race": "", onclick: (event) => {
        if (window.confirm(t("Delete this race? The laps themselves stay."))) act(() => api.teamRaceDelete(id), () => navigate(link.teamRaces()))(event);
      } }, t("Delete race")) : null,
    ]),
    out, partsCard(id, data, act));
  if (!data.laps.length) {
    container.appendChild(el("div", { class: "empty-state" }, t("No laps in this race any more.")));
    return;
  }
  container.append(driversCard(data));
  await showSession(container, data, { race: true });
}

function partsCard(id, data, act) {
  const row = (part) => {
    const left = leftOutText(part.left_out);
    return el("div", { class: "card-row", "data-part": String(part.id) }, [
      el("div", {}, [
        el("strong", {}, part.driver.name || "?"),
        el("div", { class: "subtitle" }, part.status === "in"
          ? `${tp("{0} lap", "{0} laps", part.laps)}${part.proven && data.race.team ? ` · ${t("same car according to LMU")}` : ""}` : t("waits for {0}", [data.race.owner.name || "?"])),
        left ? el("div", { class: "subtitle" }, t("left out: {0}", [left])) : null,
      ]),
      el("div", { class: "inline-form" }, [
        part.may_confirm ? el("button", { type: "button", class: "btn btn--sm", "data-confirm": "", onclick: act(() => api.teamRaceConfirm(id, part.id)) }, t("That was our car")) : null,
        part.may_remove ? el("button", { type: "button", class: "btn btn--ghost btn--sm", "data-remove": "", onclick: act(() => api.teamRaceRemove(id, part.id)) }, t("Take out")) : null,
      ]),
    ]);
  };
  const waiting = data.parts.some((part) => part.may_confirm);
  return card(t("Sessions in this race"), [
    waiting ? note(t("LMU did not say whether this was the same car (older client, another number or livery). Only confirm it when you know: with two equal cars in the race nobody else can tell them apart."), "notice") : null,
    ...data.parts.map(row),
    data.race.team ? note(t("Every driver adds his own session: open it in the Stint Analyzer, then \"Team race / join stints\".")) : null,
  ], { id: "race-parts" });
}

function driversCard(data) {
  const names = Object.fromEntries(data.drivers.map((d) => [d.driver_id, d.name]));
  const numbers = Object.fromEntries(data.laps.map((l) => [l.id, l.lap_number]));
  const changes = data.driver_changes.filter((c) => c.from !== c.to);
  return card(t("Drivers"), [
    el("div", { class: "table-scroll" }, table([t("Driver"), t("Stints"), t("Laps"), t("Driving time"), t("Best"), t("Median (clean)"), t("Fuel / lap")],
      data.drivers.map((d) => ({ cells: [d.name || dash, String(d.stints), String(d.laps), duration(d.driven_s), lapTime(d.best), lapTime(d.median), f(d.fuel_per_lap_l, 2, "L")] })))),
    changes.length ? el("ul", { class: "stint-summary__points", "data-changes": String(changes.length) }, changes.map((c) => el("li", {},
      t("After lap {0}: {1} → {2}, {3} s that nobody recorded (pit lane and stop).", [numbers[c.after_lap_id], names[c.from] || "?", names[c.to] || "?", Math.round(c.unrecorded_s)])))) : null,
  ], { id: "race-drivers" });
}

// ------------------------------------------------------------------ from a session of your own

/** The button under the head of one of your sessions. Everything is asked only when it is pressed. */
export function raceBox(data) {
  const box = el("div", { class: "race-box" });
  const closed = () => box.replaceChildren(el("button", { type: "button", class: "btn btn--ghost btn--sm", "data-race-box": "", onclick: open }, t("Team race / join stints")));
  const lapId = data.laps[0].id;

  async function open() {
    box.replaceChildren(el("div", { class: "notice" }, t("Loading …")));
    let found;
    try {
      found = await api.teamRaces({ lapId });
    } catch (err) {
      box.replaceChildren(problem(err), el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: closed }, t("Cancel")));
      return;
    }
    const out = el("div", { "aria-live": "polite" });
    const run = async (fn) => {
      out.replaceChildren();
      try {
        navigate(link.teamRace(await fn()));
      } catch (err) {
        out.replaceChildren(problem(err));
      }
    };
    const joinable = found.races.map((race) => el("button", { type: "button", class: "btn btn--ghost btn--sm", "data-join": String(race.id),
      onclick: () => run(async () => { await api.teamRaceJoin(race.id, lapId); return race.id; }) },
    `${race.name} (${race.team ? race.team.name : t("only you")}${race.drivers.length ? `: ${race.drivers.filter(Boolean).join(", ")}` : ""})`));
    const name = el("input", { type: "text", class: "input", maxlength: "80", id: "raceName", value: `${trackLabel(data.track_name)} ${dateOf(data.started).split(",")[0]}` });
    const teams = isRace(data.session_type) ? found.teams : [];
    const who = el("select", { class: "input", id: "raceTeam" }, [
      ...teams.map((team) => el("option", { value: String(team.id) }, team.name)),
      el("option", { value: "" }, t("only you (join your own stints)")),
    ]);
    box.replaceChildren(el("div", { class: "card race-box__card" }, [
      joinable.length ? el("div", {}, [el("strong", {}, t("Add this session to a race")), el("div", { class: "inline-form" }, joinable)]) : null,
      el("strong", {}, t("New race from this session")),
      el("div", { class: "inline-form" }, [
        el("label", { for: "raceName" }, t("Name")), name, el("label", { for: "raceTeam" }, t("For")), who,
        el("button", { type: "button", class: "btn btn--sm", "data-make-race": "", onclick: () => run(async () => (await api.teamRaceMake({
          lapId, teamId: Number(who.value) || null, name: name.value.trim() || trackLabel(data.track_name) })).id) }, t("Create")),
        el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: closed }, t("Cancel")),
      ]),
      teams.length || joinable.length ? note(t("In a team race the whole team sees all your laps of this race, also those that do not count. You can take them out again at any time.")) : null,
      out,
    ]));
  }

  closed();
  return box;
}
