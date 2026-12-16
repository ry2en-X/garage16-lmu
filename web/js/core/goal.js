// core/goal.js — V1.0.5 WP-G: lap-time goals per track + car model.
//
//   goalBox({ trackName, carModel, goal, best, editable, onChange })
//     goal      the server's goal (history.goal or one of GET /goals), or null = no goal yet
//     best      your best valid lap on this combination (seconds), for the "set goal" hint
//     editable  your own goal (always true on your own pages)
//     onChange  (goal | null) after saving / deleting
//   goalList({ goals })  — compact list of goals with progress bars, each linking to its training history
//   goalsCard()          — a card that loads your goals itself (for the dashboard); empty = nothing shown
//   parseLapTime("1:31.600" | "1:31,6" | "91.6") -> seconds or null,   formatGap(0.6) -> "+0.600 s"
//
// Sector gaps without sector goals are the total gap shared out in proportion to the best sector
// times — always labelled "estimated".
import { el, formatLapTime } from "./format.js";
import { t } from "./i18n.js";
import { link } from "./link.js";
import { trackLabel } from "./tracks.js";
import { trainingApi } from "./training_api.js";

export function parseLapTime(text) {
  const m = /^\s*(?:(\d{1,2}):)?(\d{1,3})(?:[.,](\d{1,3}))?\s*$/.exec(String(text ?? ""));
  if (!m) return null;
  const seconds = Number(m[2]) + (m[3] ? Number(`0.${m[3]}`) : 0);
  if (m[1] !== undefined && Number(m[2]) >= 60) return null;
  const total = (m[1] ? Number(m[1]) * 60 : 0) + seconds;
  return total > 0 ? Math.round(total * 1000) / 1000 : null;
}

export function formatGap(seconds, digits = 3) {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return "—";
  const sign = seconds > 0 ? "+" : seconds < 0 ? "−" : "±";
  return `${sign}${Math.abs(seconds).toFixed(digits)} s`;
}

function bar(pct, reached) {
  const fill = el("div", { class: `goal__fill${reached ? " goal__fill--reached" : ""}` });
  fill.style.width = `${Math.max(0, Math.min(100, pct ?? 0))}%`;
  return el("div", { class: "goal__bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(Math.round(pct ?? 0)) }, fill);
}

function progressLine(goal) {
  if (goal.best === null || goal.best === undefined) return t("No valid lap yet on this combination.");
  if (goal.reached) return t("Goal reached with {0}.", [formatLapTime(goal.best)]);
  return t("Best {0} — {1} to go", [formatLapTime(goal.best), `${goal.gap.toFixed(3)} s`]);
}

export function goalBox({ trackName, carModel, goal, best, editable = false, onChange } = {}) {
  const box = el("div", { class: "goal" });
  let current = goal || null;

  function show() {
    box.innerHTML = "";
    if (!current) {
      box.appendChild(el("div", { class: "subtitle" }, t("No goal set for this track and car.")));
      if (editable) box.appendChild(el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: edit }, t("Set goal")));
      return;
    }
    box.appendChild(el("div", { class: "goal__head" }, [
      el("span", { class: "subtitle" }, t("Goal")),
      el("span", { class: "lap-time goal__target" }, formatLapTime(current.target_time)),
    ]));
    box.appendChild(bar(current.progress_pct, current.reached));
    box.appendChild(el("div", { class: "goal__line" }, progressLine(current)));
    if (current.sectors) {
      const estimated = current.sectors.some((s) => s.estimated);
      box.appendChild(el("div", { class: "goal__sectors" }, current.sectors.map((s) =>
        el("span", { class: "tag", title: estimated ? t("Estimated: the total gap shared in proportion to your best sector times.") : "" },
          `S${s.sector} ${formatGap(s.gap)}${s.estimated ? " ~" : ""}`))));
      if (estimated) box.appendChild(el("div", { class: "subtitle" }, t("Sector gaps are estimated (~): the goal has no sector times.")));
    }
    if (current.ideal && current.ideal_gap !== null && current.ideal_gap !== undefined) {
      box.appendChild(el("div", { class: "subtitle" },
        t("Your best sectors add up to {0} (calculated, not a lap you drove): {1} against the goal.", [formatLapTime(current.ideal), formatGap(current.ideal_gap)])));
    }
    if (editable) box.appendChild(el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: edit }, t("Change goal")));
  }

  function edit() {
    box.innerHTML = "";
    const time = el("input", { type: "text", inputmode: "decimal", placeholder: "1:31.500", "aria-label": t("Goal lap time") });
    if (current) time.value = formatLapTime(current.target_time);
    const sectors = [1, 2, 3].map((n) => el("input", { type: "text", inputmode: "decimal", placeholder: `S${n}`, "aria-label": t("Sector {0} goal", [n]) }));
    if (current && current.sector_times) current.sector_times.forEach((s, i) => { sectors[i].value = s.toFixed(3); });
    const error = el("div", { class: "notice notice--error", hidden: "" });
    const fail = (message) => { error.textContent = message; error.hidden = false; };
    const save = el("button", { type: "button", class: "btn btn--sm" }, t("Save"));
    save.addEventListener("click", async () => {
      error.hidden = true;
      const filled = sectors.filter((i) => i.value.trim());
      let sectorTimes = null;
      if (filled.length) {
        sectorTimes = sectors.map((i) => parseLapTime(i.value));
        if (sectorTimes.some((s) => s === null)) return fail(t("Enter all three sector times (e.g. 28.4) or none."));
      }
      const target = time.value.trim() ? parseLapTime(time.value) : null;
      if (time.value.trim() && target === null) return fail(t("Enter the lap time like 1:31.500."));
      if (target === null && !sectorTimes) return fail(t("Enter a lap time."));
      save.disabled = true;
      try {
        current = await trainingApi.saveGoal({ trackName, carModel, targetTime: target, sectorTimes });
        if (onChange) onChange(current);
        show();
      } catch (err) {
        fail(err.message);
        save.disabled = false;
      }
    });
    const actions = [save, el("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: show }, t("Cancel"))];
    if (current) {
      actions.push(el("button", {
        type: "button", class: "btn btn--ghost btn--sm",
        onclick: async () => {
          try {
            await trainingApi.deleteGoal(trackName, carModel);
            current = null;
            if (onChange) onChange(null);
            show();
          } catch (err) {
            fail(err.message);
          }
        },
      }, t("Delete goal")));
    }
    box.append(
      el("div", { class: "field" }, [el("label", {}, t("Goal lap time")), time]),
      el("details", {}, [el("summary", {}, t("Sector goals (optional)")), el("div", { class: "goal__sector-inputs" }, sectors)]),
      best ? el("div", { class: "subtitle" }, t("Your best so far: {0}", [formatLapTime(best)])) : null,
      error, el("div", { class: "inline-form" }, actions));
    time.focus();
  }

  show();
  return box;
}

export function goalList({ goals = [] } = {}) {
  const list = el("div", { class: "goal-list" });
  for (const g of goals) {
    list.appendChild(el("a", { class: "goal-list__item", href: link.training({ track: g.track_name, car: g.car_model }) }, [
      el("div", { class: "goal-list__name" }, `${trackLabel(g.track_name)} · ${g.car_model}`),
      bar(g.progress_pct, g.reached),
      el("div", { class: "subtitle" }, `${t("Goal")} ${formatLapTime(g.target_time)} · ${progressLine(g)}`),
    ]));
  }
  return list;
}

export function goalsCard() {
  const card = el("div", { class: "card goals-card", hidden: "" }, [el("h2", {}, t("Goals"))]);
  trainingApi.goals().then((res) => {
    if (!res.goals || !res.goals.length) return;
    card.appendChild(goalList({ goals: res.goals }));
    card.hidden = false;
  }).catch(() => {});
  return card;
}
