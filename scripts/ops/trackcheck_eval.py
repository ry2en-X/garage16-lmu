"""
scripts/ops/trackcheck_eval.py — how often is the track-limit decision right?

Precision, recall, false-positive and false-negative rate of the lap decision
(server/laps/lap_decision.py) on a LABELLED set of laps, always with the case counts.

    python -m scripts.ops.trackcheck_eval
        The synthetic reference set: the curated cases (tests/helpers/trackcheck_cases.py) plus a
        generated grid (3 tracks x 2 cars x 5 seeds x 2 noise levels x 8 situations). The label of
        every lap comes from its geometry (tests/helpers/trackcheck.py), not from Garage16's rules.
        --json FILE / --markdown FILE write the results; --quick runs the curated cases only.

    python -m scripts.ops.trackcheck_eval --labels labels.csv
        REAL laps from the database, labelled by a person (docs/NAS_MESSUNGEN.md, Teil D; the list to
        fill in is docs/trackcheck_labels_vorlage.csv). "-" reads the list from stdin. V1.0.9: columns
        Runde;Einstufung;Bemerkung with "sauber" or "über der Linie" as Excel saves them, or as before
        lap_id,label[,note] with "clean" or "violation" (read_labels). Whatever cannot be used is
        skipped and listed. Every lap is judged again with the current rules from its stored file
        and check inputs (nothing is changed), and its stored verdict is reported next to it.

Definitions (positive = the label says "violation"):
  flagged       the decision is REVIEW or INVALID (the lap is not counted automatically)
  precision     TP / (TP + FP)       of the flagged laps, how many really were violations
  recall        TP / (TP + FN)       of the violations, how many were flagged
  FPR           FP / (FP + TN)       of the clean laps, how many were flagged
  FNR           FN / (FN + TP)       of the violations, how many passed as VALID
The same four for "invalidated" (INVALID only). Laps whose recording was manipulated or is
insufficient are reported separately (share not passed as VALID): they have no geometric label
that a rate could be computed against.

The synthetic numbers measure the rules against a model of LMU — they are NOT a measurement of
real-world accuracy. Only --labels with real laps is.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def rates(rows, positive_status=("review", "invalid")) -> dict:
    tp = sum(1 for r in rows if r["label"] == "violation" and r["status"] in positive_status)
    fn = sum(1 for r in rows if r["label"] == "violation" and r["status"] not in positive_status)
    fp = sum(1 for r in rows if r["label"] == "clean" and r["status"] in positive_status)
    tn = sum(1 for r in rows if r["label"] == "clean" and r["status"] not in positive_status)

    def ratio(a, b):
        return round(a / b, 4) if b else None
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "n": tp + fp + tn + fn,
            "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "fpr": ratio(fp, fp + tn), "fnr": ratio(fn, fn + tp)}


def grid():
    from tests.helpers.trackcheck import CARS, TRACKS, Excursion, Scenario
    from tests.helpers.trackcheck_cases import GRASS_SPOTS

    out = []
    for track in TRACKS:
        section, kerb = GRASS_SPOTS[track]
        for car in CARS:
            for seed in range(5):
                for noise in (0.0, 1.0):
                    base = dict(track=track, car=car, seed=seed, noise=noise)
                    tag = f"{track}/{car.name}/seed{seed}/noise{noise:g}"
                    out.append(Scenario(f"grid clean {tag}", **base))
                    out.append(Scenario(f"grid kerbs {tag}", line="kerbs", **base))
                    for lmu in ("strict", "lenient", "silent"):
                        out.append(Scenario(f"grid off ({lmu}) {tag}", excursions=(Excursion(section, kerb + 0.3),),
                                            lmu=lmu, **base))
                    out.append(Scenario(f"grid 5 cm inside {tag}", excursions=(Excursion(section, -0.05),), lmu="silent", **base))
                    out.append(Scenario(f"grid 5 cm beyond {tag}", excursions=(Excursion(section, 0.05),), lmu="silent", **base))
                    out.append(Scenario(f"grid two wheels off {tag}", excursions=(Excursion(section, -0.3),), lmu="silent", **base))
    return out


def judge_synthetic(scenarios):
    from tests.helpers.trackcheck import judge

    rows = []
    for sc in scenarios:
        check, lap, _df = judge(sc)
        manipulated = bool(sc.manipulations) or sc.frame_hz < 10 or (sc.drop is not None and sc.drop[1] > 1.0)
        rows.append({"name": sc.name, "label": lap.label, "status": check.status, "expected": sc.expected,
                     "manipulated": manipulated and "duplicate_rows" not in sc.manipulations and "drop_093" not in sc.manipulations
                     and "late_start" not in sc.manipulations,
                     "codes": [f.code for f in check.verdict.findings if f.severity != "info"]})
    return rows


def summarize(rows) -> dict:
    plain = [r for r in rows if not r.get("manipulated")]
    manipulated = [r for r in rows if r.get("manipulated")]
    return {
        "flagged": rates(plain),
        "invalidated": rates(plain, ("invalid",)),
        "manipulated": {"n": len(manipulated), "not_valid": sum(1 for r in manipulated if r["status"] != "valid"),
                        "passed_as_valid": [r["name"] for r in manipulated if r["status"] == "valid"]},
        "false_negatives": [r["name"] for r in plain if r["label"] == "violation" and r["status"] == "valid"],
        "false_positives": [r["name"] for r in plain if r["label"] == "clean" and r["status"] != "valid"],
        "status_counts": {f"{label} -> {status}": n for (label, status), n in
                          Counter((r["label"], r["status"]) for r in plain).most_common()},
    }


def markdown(title: str, summary: dict) -> str:
    def row(name, m):
        def pct(x):
            return "–" if x is None else f"{100 * x:.1f} %"
        return (f"| {name} | {m['n']} | {m['tp']} | {m['fp']} | {m['tn']} | {m['fn']} | {pct(m['precision'])} | "
                f"{pct(m['recall'])} | {pct(m['fpr'])} | {pct(m['fnr'])} |")
    lines = [f"### {title}", "",
             "| Decision counted as positive | n | TP | FP | TN | FN | Precision | Recall | FPR | FNR |",
             "|---|---|---|---|---|---|---|---|---|---|",
             row("REVIEW or INVALID (not counted automatically)", summary["flagged"]),
             row("INVALID only (rejected automatically)", summary["invalidated"]), ""]
    m = summary["manipulated"]
    if m["n"]:
        lines.append(f"Manipulated / insufficient recordings: {m['not_valid']} of {m['n']} not passed as VALID"
                     + (f" (passed: {', '.join(m['passed_as_valid'])})" if m["passed_as_valid"] else "") + ".")
    if summary["false_negatives"]:
        lines.append(f"False negatives ({len(summary['false_negatives'])}): " + "; ".join(summary["false_negatives"][:12])
                     + (" …" if len(summary["false_negatives"]) > 12 else ""))
    if summary["false_positives"]:
        lines.append(f"False positives ({len(summary['false_positives'])}): " + "; ".join(summary["false_positives"][:12]))
    return "\n".join(lines) + "\n"


# What a person may write (folded: lower case, umlauts and ß spelled out, single spaces)
LABELS = {"clean": "clean", "sauber": "clean", "violation": "violation", "ueber der linie": "violation", "uber der linie": "violation",
          "ueber linie": "violation", "verstoss": "violation"}
COLUMNS = {"lap_id": "lap", "runde": "lap", "runden-id": "lap", "label": "label", "einstufung": "label", "note": "note", "bemerkung": "note"}


def _fold(text) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip().lower())
    for a, b in (("a\u0308", "ä"), ("o\u0308", "ö"), ("u\u0308", "ü"), ("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    return text.strip(" .\"'")


def read_labels(data: bytes):
    """([(lap id, "clean" | "violation", note)], [(what was written, why it is skipped)]). Excel saves a German
    list with semicolons and either as UTF-8 with a BOM or in the Windows code page; both are read, commas and tabs too.
    A lap may be written as its number or as the address of its analysis page. ValueError: not such a list at all."""
    for encoding in ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("die Datei ist keine Textdatei (in Excel als CSV speichern)")
    lines = text.splitlines(keepends=True)
    while lines and (not lines[0].strip(" ;,\t\r\n") or lines[0].lower().startswith("sep=")):
        lines.pop(0)
    head = lines[0] if lines else ""
    delimiter = max(";,\t", key=head.count)
    table = csv.reader(io.StringIO("".join(lines), newline=""), delimiter=delimiter)
    names = [COLUMNS.get(_fold(name)) for name in next(table, [])]
    if "lap" not in names or "label" not in names:
        raise ValueError("die erste Zeile muss Runde;Einstufung;Bemerkung heißen (Vorlage: docs/trackcheck_labels_vorlage.csv)")
    found, skipped = {}, []
    for cells in table:
        row = {name: cell.strip() for name, cell in zip(names, cells) if name}
        lap, label, note = row.get("lap", ""), row.get("label", ""), row.get("note", "")
        if not (lap or label) or lap.lower().startswith("beispiel"):
            continue
        number = re.fullmatch(r"#?(\d{1,9})|.*/analysis/(\d{1,9})(?:[/?#].*)?", lap)
        if number is None:
            skipped.append((lap or "(leer)", "keine Runden-Nummer"))
            continue
        lap_id = int(number.group(1) or number.group(2))
        verdict = LABELS.get(_fold(label))
        if verdict is None:
            skipped.append((lap_id, f"Einstufung {label!r}: nur 'sauber' oder 'über der Linie'" if label else "noch nicht eingestuft"))
        elif lap_id not in found:
            found[lap_id] = (lap_id, verdict, note)
        elif found[lap_id] is not None and found[lap_id][1] != verdict:
            skipped.append((lap_id, "zweimal mit verschiedener Einstufung"))
            found[lap_id] = None            # contradicting: neither counts
    return [r for r in found.values() if r is not None], skipped


def in_words(rows, skipped) -> str:
    """The result for the person who filled in the list (German, like the guide)."""
    lines = [f"Ausgewertet: {len(rows)} Runden" + (f", ausgelassen: {len(skipped)}" if skipped else "") + "."]
    for label, wrong, right, name, bad in (("clean", ("review", "invalid"), ("valid",), "Sauber", "trotzdem in die Prüfung oder ungültig"),
                                           ("violation", ("valid",), ("review", "invalid"), "Über der Linie", "nicht erkannt")):
        mine = [r for r in rows if r["label"] == label]
        missed = [r for r in mine if r["status"] in wrong]
        lines.append(f"{name}: {len(mine)} Runde{'' if len(mine) == 1 else 'n'}, {sum(r['status'] in right for r in mine)} richtig, {len(missed)} {bad}"
                     + (": " + ", ".join(str(r["lap_id"]) for r in missed) if missed else "") + ".")
    if len(rows) < 20:
        lines.append("Weniger als 20 Runden: Die Quoten unten sagen noch wenig.")
    return "\n".join(lines) + "\n"


def real_labels(path: Path):
    from types import SimpleNamespace

    from server.laps import integrity
    from server.core.database import SessionLocal
    from server.laps.lap_check import check_lap, inputs_for_lap
    from server.core.models import Lap

    rows = []
    wanted, skipped = read_labels(sys.stdin.buffer.read() if str(path) == "-" else path.read_bytes())
    with SessionLocal() as db:
        for lap_id, label, note in wanted:
            lap = db.get(Lap, lap_id)
            if lap is None:
                skipped.append((lap_id, "diese Runde gibt es nicht"))
                continue
            checked = integrity.verify(lap)
            if not checked.ok:
                skipped.append((lap_id, f"die Telemetrie-Datei fehlt oder ist beschädigt ({checked.status})"))
                continue
            path_ok, _ = integrity.resolve_inside_storage(lap.telemetry_path)
            inputs = inputs_for_lap(lap)
            meta = SimpleNamespace(track_name=lap.track_name, lap_time=lap.lap_time, sector_times=lap.sector_times or [],
                                   sample_count=lap.sample_count, tail_samples=None, game_lap_state=None, lap_report=None,
                                   track_grip_level=None, fixed_setup=None, track_limits_steps_per_point=None,
                                   track_limits_steps_per_penalty=None, lap_context=lap.lap_context)
            check = check_lap(db, path_ok, meta, client_valid=bool(inputs.get("client_valid", True)), exclude_lap_id=lap.id,
                              inputs=inputs, client_version=lap.client_version, driver_id=lap.driver_id, car_model=lap.car_model)
            stored = "invalid" if not lap.is_valid else ((lap.validation or {}).get("status") or "valid")
            rows.append({"name": f"lap {lap_id} {lap.track_name} {note}".strip(), "lap_id": lap_id,
                         "label": label, "status": check.status, "stored_status": stored,
                         "codes": [f.code for f in check.verdict.findings if f.severity != "info"]})
        db.rollback()          # nothing is ever written
    return rows, skipped


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--labels", metavar="FILE", help="a filled-in docs/trackcheck_labels_vorlage.csv; - = stdin")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--json")
    parser.add_argument("--markdown")
    args = parser.parse_args(argv)

    if args.labels:
        try:
            rows, skipped = real_labels(Path(args.labels))
        except (OSError, ValueError) as exc:
            print(f"Die Liste kann nicht gelesen werden: {exc}", file=sys.stderr)
            return 2
        if not rows:
            print("Keine Runde zum Auswerten. " + "; ".join(f"{a}: {b}" for a, b in skipped), file=sys.stderr)
            return 1
        result = {"source": "real laps (labelled)", "current_rules": summarize(rows),
                  "stored_verdicts": summarize([{**r, "status": r["stored_status"]} for r in rows]),
                  "rows": rows, "skipped": skipped}
        text = (in_words(rows, skipped) + "\n" + markdown(f"Real laps, current rules (n = {len(rows)})", result["current_rules"])
                + "\n" + markdown("Real laps, verdicts stored at upload", result["stored_verdicts"]))
        if skipped:
            text += "\nAusgelassen: " + "; ".join(f"{a}: {b}" for a, b in skipped) + "\n"
    else:
        from tests.helpers.trackcheck_cases import cases

        curated = judge_synthetic(cases())
        result = {"source": "synthetic reference set", "curated": summarize(curated),
                  "curated_mismatches": [r["name"] for r in curated if r["status"] != r["expected"]]}
        text = markdown(f"Curated reference cases (n = {len(curated)})", result["curated"])
        if not args.quick:
            generated = judge_synthetic(grid())
            result["grid"] = summarize(generated)
            text += "\n" + markdown(f"Generated grid (n = {len(generated)})", result["grid"])
        if result["curated_mismatches"]:
            text += "\nCurated cases deciding differently than expected: " + "; ".join(result["curated_mismatches"]) + "\n"
    print(text)
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    if args.markdown:
        Path(args.markdown).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
