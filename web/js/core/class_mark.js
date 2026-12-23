// core/class_mark.js — a car class is shown in the same colour everywhere (V1.0.8; the circuit page began in V1.0.7).
// The colour itself is in css/styles.css: [data-color="gt3"] sets --class for everything inside. The name is always
// written next to it, so nothing depends on seeing the colour. On the circuit page, where classes are the subject,
// they are filled badges; in every other table a small square, because green and gold already mean something there.

import { el } from "./format.js";
import { slugify } from "./link.js";

export const classColor = (name) => slugify(name);

// V1.0.9: LMU's bare "LMP2" is "LMP2 ELMS" — old links (/circuits?class=lmp2, /leaderboard/<track>/lmp2) still say "lmp2"
export const currentClassSlug = (slug) => (slug === "lmp2" ? "lmp2-elms" : slug);

export function classDot(name) {
  return name ? el("span", { class: "class-dot", "data-color": classColor(name) }, name) : "—";
}
