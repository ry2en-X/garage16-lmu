// analysis/review_bar.js — V1.1.2: the admin decides on a waiting lap where he looks at it. The bar is there only in a
// tab in which the admin area was opened (core/admin_store.js keeps the token per tab), and only for a lap that waits;
// the server checks the token on every decision. The driver of a lap reads the admin's reason above the analysis.

import { adminStore } from "../core/admin_store.js";
import { api } from "../core/api.js";
import { allFindings, findingLine } from "../core/findings.js";
import { el, formatLapTime } from "../core/format.js";
import { t } from "../core/i18n.js";
import { link } from "../core/link.js";
import { navigate } from "../core/router.js";

const OPEN = ["held", "pending"];
export const isFurther = (lap) => lap.review_status === "pending" && lap.validation?.review?.decision === "further";

export function reviewNote(lap) {
  return lap && lap.review_note ? el("div", { class: "notice", "data-review-note": "" }, t("Reason given by the admin: {0}", [lap.review_note])) : null;
}

/** The bar for lap `id`, or null when nobody decides here. */
export async function reviewBar(id) {
  const token = adminStore.getToken();
  if (!token) return null;
  let lap;
  let queue;
  try {
    [lap, queue] = await Promise.all([api.adminGetLap(token, id), api.adminReviewQueue(token, "pending")]);
  } catch {
    return null;       // an old token, or the admin area is closed: the analysis itself does not need it
  }
  if (!OPEN.includes(lap.review_status)) return null;
  const rest = queue.filter((l) => l.id !== lap.id && !isFurther(l));
  const next = () => navigate(rest.length ? link.analysis({ a: rest[0].id }) : "/admin");

  const reason = el("input", { type: "text", id: "reviewReason", maxlength: "500", placeholder: t("Reason (optional, the driver sees it)") });
  const out = el("div", { "aria-live": "polite" });
  const buttons = [];
  const button = (kind, label, decision) => {
    const node = el("button", { class: `btn ${kind}`, type: "button", "data-decision": decision }, label);
    node.addEventListener("click", async () => {
      buttons.forEach((b) => { b.disabled = true; });
      out.replaceChildren();
      try {
        await api.adminReviewLap(token, lap.id, decision, reason.value.trim() || undefined);
        next();
      } catch (err) {
        out.replaceChildren(el("div", { class: "notice notice--error" }, err.message));
        buttons.forEach((b) => { b.disabled = false; });
      }
    });
    buttons.push(node);
    return node;
  };
  const findings = allFindings(lap.validation).filter((f) => f.severity !== "info");
  const fair = lap.validation?.fair_play;
  return el("section", { class: "review-bar", "aria-label": t("Admin review"), "data-review-bar": String(lap.id) }, [
    el("div", { class: "review-bar__head" }, [
      el("strong", {}, `${t("Admin review")} — ${lap.driver_name} · ${formatLapTime(lap.lap_time)}`),
      el("span", { class: "tag" }, isFurther(lap) ? t("Further review: counts for now") : lap.review_status === "held" ? t("waiting — not counted") : t("counts provisionally")),
      el("span", { class: "subtitle" }, t("{0} more waiting", [rest.length])),
    ]),
    el("ul", { class: "review__findings" }, [
      ...findings.map((f) => el("li", {}, findingLine(f))),
      fair ? el("li", {}, t("New driver ({0} official laps before): this lap beats the Garage16 Best of {1}. Check it in the analysis before it counts.",
        [fair.official_laps_before, formatLapTime(fair.garage16_best_before)])) : null,
    ]),
    el("div", { class: "field" }, [el("label", { class: "visually-hidden", for: "reviewReason" }, t("Reason (optional, the driver sees it)")), reason]),
    el("div", { class: "inline-form" }, [
      button("btn--danger", t("Invalid"), "invalidate"),
      button("", t("Valid"), "clear"),
      button("btn--ghost", t("Further review"), "further"),
      el("button", { class: "btn btn--ghost", type: "button", onclick: next }, rest.length ? t("Skip") : t("Back to the admin area")),
    ]),
    out,
  ]);
}
