// V1.0.9 (A1/A2): the findings about forged lap times and copied laps have readable texts, in both languages.
import assert from "node:assert/strict";

globalThis.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const { findingText, ruleTitle } = await import("../../web/js/core/findings.js");
const { DE } = await import("../../web/js/core/i18n/de.js");
const { initLanguage, setLanguage } = await import("../../web/js/core/i18n.js");

const FINDINGS = {
  lap_time_mismatch: [{ lap_time: 87.5, telemetry_s: 90, difference_s: 2.5, limit_s: 0.5 },
    "Reported lap time 87.500 s, but the telemetry takes 90.000 s (difference 2.500 s, allowed 0.5 s)",
    "Gemeldete Rundenzeit 87.500 s, die Telemetrie dauert aber 90.000 s (Unterschied 2.500 s, erlaubt 0.5 s)"],
  lap_time_repeated: [{ lap_time: 79.523 }, "LMU showed no new time after this lap, only that of an earlier lap (79.523 s)",
    "LMU hat nach dieser Runde keine neue Zeit gezeigt, nur die einer früheren Runde (79.523 s)"],
  sector_times_mismatch: [{ sector: 1, reported_s: 28.1, measured_s: 29.6, difference_s: 1.5 },
    "Sector 1 ends at 28.100 s according to the sector times, at 29.600 s according to the telemetry",
    "Sektor 1 endet laut Sektorzeiten bei 28.100 s, laut Telemetrie bei 29.600 s"],
  track_length_mismatch: [{ length_m: 3670, usual_m: 7000 },
    "The lap ends after 3670 m, laps on this layout usually after 7000 m",
    "Die Runde endet nach 3670 m, Runden auf diesem Layout sonst nach 7000 m"],
  track_path_mismatch: [{ share_pct: 62 }, "On 62 % of the lap the car is not where this layout runs",
    "Auf 62 % der Runde ist das Auto nicht dort, wo dieses Layout verläuft"],
  car_signals_mismatch: [{ signals: [{ signal: "rpm", value: 9400, known: 8200 }, { signal: "gear", value: 7, known: 6 },
    { signal: "tank", value: 90, known: 104 }, { signal: "hybrid", value: 1, known: 0 }] },
    "Does not fit this car: engine speed 9400 rpm (known: 8200), gear 7 (known: up to 6), tank 90 l (known: 104 l), hybrid: yes (known: no)",
    "Passt nicht zu diesem Auto: Drehzahl 9400 U/min (bekannt: 8200), Gang 7 (bekannt: bis 6), Tank 90 l (bekannt: 104 l), Hybrid: ja (bekannt: nein)"],
  telemetry_near_copy: [{ share_pct: 97, lap_id: 12, own: false }, "97 % identical to lap 12 by another driver",
    "Zu 97 % identisch mit Runde 12 eines anderen Fahrers"],
};

for (const [code, [detail, english, german]] of Object.entries(FINDINGS)) {
  setLanguage("en");
  assert.equal(findingText({ code, detail }), english);
  assert.notEqual(ruleTitle(code), code);
  assert.ok(DE[ruleTitle(code)], `${code}: rule title without a German text`);
  assert.notEqual(findingText({ code }), code, "no detail: still a text, no crash");
  setLanguage("de");
  await initLanguage();
  assert.equal(findingText({ code, detail }), german);
}
setLanguage("en");
assert.equal(findingText({ code: "telemetry_near_copy", detail: { share_pct: 97, lap_id: 12, own: true } }), "97 % identical to lap 12 by the same driver");

console.log("V109_LAP_FINDINGS-OK");
