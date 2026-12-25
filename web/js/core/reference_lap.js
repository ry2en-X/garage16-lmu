// core/reference_lap.js — V1.1: the reference lap of Lap 1's track and car, in the LapTime Analyzer: keep one of the
// drawn laps, remove it, compare with it. A lap that can no longer be used is a sentence, not an error.
//
//   referenceControl({ lapA, lapB, onCompare })   lapA / lapB: the lap headers of the comparison

import { el, formatLapTime } from "./format.js";
import { t } from "./i18n.js";
import { helpNote } from "../analysis/help.js";
import { myLapsApi } from "./my_laps_api.js";

export function referenceStateText(state) {
  return ({
    deleted: t("Your reference lap for this track and car was deleted. Choose a new one."),
    not_visible: t("You can no longer open your reference lap (it was set to invalid or set aside). Choose a new one."),
    invalid: t("Your reference lap is invalid. You can still compare with it, but overlays will not use it."),
    not_official: t("Your reference lap does not count officially (waiting for review or not scored). You can still compare with it, but overlays will not use it."),
  })[state] || "";
}

export function referenceControl({ lapA, lapB = null, onCompare }) {
  const host = el("div", { class: "reference-lap" });
  const track = lapA.track_name;
  const car = lapA.car_model || lapA.car_name;
  // the laps on the page that can be the reference of this track and car
  const candidates = [["a", lapA], ["b", lapB]]
    .filter(([, lap]) => lap && lap.track_name === track && (lap.car_model || lap.car_name) === car);
  let reference = null;

  function button(label, name, onClick) {
    const node = el("button", { type: "button", class: "btn btn--ghost btn--sm", "data-ref": name }, label);
    node.addEventListener("click", async () => {
      node.disabled = true;
      try {
        await onClick();
        draw();
      } catch (err) {
        draw(err.message);
      }
    });
    return node;
  }

  function draw(error) {
    const shown = reference && reference.lap_id != null;
    const sideOf = shown ? candidates.find(([, lap]) => lap.id === reference.lap_id)?.[0] : null;
    let what = t("none for this track and car");
    if (shown) {
      what = `${formatLapTime(reference.lap_time)} · ${reference.own ? t("your lap") : reference.driver_name}`;
      if (sideOf) what += ` (${sideOf === "a" ? t("Lap 1") : t("Lap 2")})`;
    } else if (reference) what = "—";
    const actions = [];
    if (shown && reference.lap_id !== lapA.id && reference.lap_id !== lapB?.id) {
      actions.push(button(t("Compare with reference"), "compare", async () => onCompare(reference.lap_id)));
    }
    for (const [side, lap] of candidates) {
      if (reference?.lap_id === lap.id) continue;
      actions.push(button(side === "a" ? t("Set Lap 1 as reference") : t("Set Lap 2 as reference"), `set-${side}`, async () => {
        reference = await myLapsApi.setReference(lap.id, track, car);
      }));
    }
    if (reference) {
      actions.push(button(t("Remove reference"), "remove", async () => {
        await myLapsApi.deleteReference(track, car);
        reference = null;
      }));
    }
    const hint = reference ? referenceStateText(reference.state) : "";
    host.replaceChildren(...[
      el("div", { class: "reference-lap__row" }, [
        el("span", { class: "reference-lap__what" }, [el("strong", {}, `${t("Reference lap")}: `), what]),
        el("span", { class: "reference-lap__actions" }, actions),
        helpNote(t("One reference lap per track layout and car, yours to compare with. Overlays will use it only while it is valid and counts officially.")),
      ]),
      hint ? el("div", { class: "notice notice--basic", "data-ref-state": reference.state }, hint) : null,
      error ? el("div", { class: "notice notice--error" }, error) : null,
    ].filter(Boolean));
  }

  myLapsApi.references(track, car)
    .then((data) => {
      reference = data?.reference_laps?.[0] || null;
      draw();
    })
    .catch(() => {});   // an older server: nothing is shown
  return host;
}
