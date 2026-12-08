"""Umbrales GOP fijos por contraste reconocido; sin entrenamiento de pesos.

Exploración posterior a los resultados del comité. No es prueba final.
"""

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

from calibrate import apply, fit
from committee import hypothesis
from metrics import counts, speaker_bootstrap
from smoke import sha256


def contrast_key(row):
    alternative = hypothesis(row["observed"])
    if not row["free_disagreement"] or alternative is None or not math.isfinite(row["posterior_score"]):
        return None
    return row["expected"] + ":" + " ".join(alternative)


def decision(row, profile):
    key = contrast_key(row)
    threshold = profile["thresholds"].get(key)
    return {"contrast": key, "threshold": threshold,
            "status": "uncalibrated" if threshold is None else "review" if row["posterior_score"] >= threshold else "no_flag"}


def prepare(rows):
    return [{**r, "phone": r["expected"], "expected": contrast_key(r), "score": r["posterior_score"],
             "diagnostic_available": False} for r in rows]


def fitted(rows, target):
    thresholds, support = fit([r for r in rows if r["expected"] is not None], target)
    return thresholds, support


def summary(rows):
    return {"detection": counts(rows, 0.), "bootstrap_95": speaker_bootstrap(rows, 0.),
            "opportunities": len(rows), "evaluated_opportunities": sum(r["calibration_supported"] for r in rows),
            "errors_not_evaluated": sum(not r["calibration_supported"] and r["kind"] != "correct" for r in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/apr/runs/huper-validation-v2"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    source = json.loads((args.input / "report.json").read_text())
    protocol_path = Path(__file__).with_name("protocol.json")
    protocol = json.loads(protocol_path.read_text())
    if source["protocol_sha256"] != sha256(protocol_path) or source["failures"]:
        raise ValueError("Fuentes incompatibles o incompletas")
    rows = prepare([json.loads(l) for l in (args.input / "units.jsonl").read_text().splitlines()])
    if {r["speaker"] for r in rows} != set(protocol["speakers"]["validation"]) or len(rows) != source["units"]:
        raise ValueError("Partición/cobertura incompatible")
    thresholds, support = fitted(rows, .80)
    in_sample = apply(rows, thresholds)
    held_out, folds = [], {}
    for speaker in sorted({r["speaker"] for r in rows}):
        train = [r for r in rows if r["speaker"] != speaker]
        th, _ = fitted(train, .80)
        held_out.extend(apply([r for r in rows if r["speaker"] == speaker], th))
        folds[speaker] = {"thresholds": th, "training_speakers": sorted({r["speaker"] for r in train})}
    report = {"purpose": "exploratory_fixed_GOP_thresholds_per_contrast_no_weight_training_not_final_test",
              "date": datetime.now(timezone.utc).isoformat(), "command": [sys.executable, *sys.argv],
              "protocol_sha256": sha256(protocol_path), "model": source["model"],
              "source_report_sha256": sha256(args.input / "report.json"), "source_units_sha256": sha256(args.input / "units.jsonl"),
              "source_hashes": {n: sha256(Path(__file__).with_name(n)) for n in ("calibrate_contrasts.py", "calibrate.py", "committee.py", "metrics.py")},
              "calibration_target": .80, "official_precision_goal": .70, "minimum_detections": 20, "minimum_detection_speakers": 3,
              "support": support, "folds": folds, "in_sample": summary(in_sample), "held_out": summary(held_out),
              "by_l1": {l1: summary([r for r in held_out if r["l1"] == l1]) for l1 in sorted({r["l1"] for r in rows})},
              "limitations": ["Explored after other validation studies; not independent confirmation.",
                              "Thresholds do not transfer automatically to eSpeak anchors or pedagogical errors.",
                              "Grouped alternatives condition the threshold, not a verified produced-phone diagnosis.",
                              "Abstentions remain non-detections in the full recall denominator."]}
    args.output.mkdir(parents=True)
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "held-out.jsonl").write_text("".join(json.dumps(r) + "\n" for r in held_out))
    profile = {"model": source["model"], "thresholds": thresholds, "method": "posterior_score_per_contrast",
               "calibration_version": "s01-huper-fixed-contrasts-v1", "status": "experimental_not_pedagogically_approved",
               "source_report_sha256": sha256(args.output / "report.json")}
    (args.output / "profile.json").write_text(json.dumps(profile, indent=2) + "\n")
    print(json.dumps({"in_sample": report["in_sample"], "held_out": report["held_out"],
                      "supported_contrasts": [k for k,v in thresholds.items() if v is not None]}, indent=2))


if __name__ == "__main__":
    main()
