"""Exploración de umbrales GOP fijos por sonido; conserva comparación con umbral global.

No entrena una red/clasificador. Ajusta umbrales solamente en hablantes de validación.
La evaluación dejando fuera un hablante describe estabilidad; no es la prueba final.
"""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from metrics import counts, select_threshold, speaker_bootstrap
from smoke import sha256


def fit(rows, target_precision=.70, min_detections=20, min_speakers=3):
    groups = defaultdict(list)
    for row in rows:
        groups[row["expected"]].append(row)
    thresholds = {}
    support = {}
    for phone, group in sorted(groups.items()):
        threshold, metrics, _ = select_threshold(group, target_precision=target_precision)
        detections = [r for r in group if r["score"] >= threshold]
        speakers = sorted({r["speaker"] for r in detections})
        accepted = (metrics["precision"] >= target_precision and len(detections) >= min_detections
                    and len(speakers) >= min_speakers)
        thresholds[phone] = threshold if accepted else None
        support[phone] = {"threshold": thresholds[phone], "calibration_counts": metrics,
                          "detection_speakers": speakers, "enabled": accepted}
    return thresholds, support


def apply(rows, thresholds):
    output = []
    for row in rows:
        threshold = thresholds.get(row["expected"])
        output.append({**row, "raw_score": row["score"], "sound_threshold": threshold,
                       "score": row["score"] - threshold if threshold is not None else -1.,
                       "calibration_supported": threshold is not None})
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--score", choices=["score", "posterior_score"], default="posterior_score")
    parser.add_argument("--target-precision", type=float, default=.70)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    rows = [json.loads(line) for line in (args.input / "units.jsonl").read_text().splitlines()]
    rows = [{**r, "score": r[args.score]} for r in rows]
    thresholds, support = fit(rows, args.target_precision)
    fitted = apply(rows, thresholds)
    held_out, folds = [], {}
    for speaker in sorted({r["speaker"] for r in rows}):
        train = [r for r in rows if r["speaker"] != speaker]
        validation = [r for r in rows if r["speaker"] == speaker]
        fold_thresholds, _ = fit(train, args.target_precision)
        predicted = apply(validation, fold_thresholds)
        held_out.extend(predicted)
        folds[speaker] = {"counts": counts(predicted, 0.), "thresholds": fold_thresholds}
    report = {"purpose": "exploratory_validation_calibration_not_final_test",
              "date": datetime.now(timezone.utc).isoformat(), "command": [sys.executable, *sys.argv],
              "source_report_sha256": sha256(args.input / "report.json"), "score_field": args.score,
              "source_hashes": {p: sha256(Path(__file__).with_name(p)) for p in ["calibrate.py", "metrics.py"]},
              "target_precision": args.target_precision, "min_detections": 20, "min_speakers": 3,
              "runtime": "fixed GOP threshold per expected sound; no classifier; no adaptation at runtime",
              "support": support, "metrics_in_sample": counts(fitted, 0.),
              "bootstrap_in_sample": speaker_bootstrap(fitted, 0.),
              "leave_one_validation_speaker_out": {"metrics": counts(held_out, 0.),
                  "bootstrap": speaker_bootstrap(held_out, 0.), "folds": folds},
              "by_l1_in_sample": {l1: counts([r for r in fitted if r["l1"] == l1], 0.)
                                  for l1 in sorted({r["l1"] for r in fitted})},
              "limitations": ["Seis hablantes, uno por L1: L1 y hablante están confundidos.",
                  "La política por sonido se exploró después del resultado global débil; no fue preregistrada.",
                  "Dejar fuera un hablante de validación no sustituye la prueba final ni valida RNF-06.",
                  "Los sonidos deshabilitados no generan detecciones; sus oportunidades permanecen en las métricas."]}
    args.output.mkdir(parents=True)
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "profile.json").write_text(json.dumps({"method": args.score,
        "thresholds": thresholds, "target_precision": args.target_precision,
        "source_report_sha256": sha256(args.output / "report.json"),
        "status": "experimental_not_approved_for_product"}, indent=2) + "\n")
    with (args.output / "units.jsonl").open("w") as stream:
        for row in fitted:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"calibration": report["metrics_in_sample"],
                      "leave_one_speaker_out": report["leave_one_validation_speaker_out"]["metrics"],
                      "enabled_sounds": [p for p, t in thresholds.items() if t is not None]}, indent=2))


if __name__ == "__main__":
    main()
