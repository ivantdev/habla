"""Compara puntuador publicado con GOP sin entrenar ni usar la prueba final."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import numpy as np
import soundfile as sf
import torch

from calibrate import apply, fit
from metrics import counts, select_threshold, speaker_bootstrap
from phonoryx import Phonoryx, REVISION, BASE_REVISION
from smoke import sha256


HERE = Path(__file__).resolve().parent


def predict(rows, policy, protocol):
    eligible = [r for r in rows if r["quality_available"]]
    if not eligible:
        return {}
    if policy == "global_p70":
        threshold, _, _ = select_threshold(eligible, target_precision=protocol["target_precision"])
        return {p: threshold for p in {r["expected"] for r in eligible}}
    thresholds, _ = fit(eligible, target_precision=protocol["target_precision"],
                        min_detections=protocol["min_detections"], min_speakers=protocol["min_detection_speakers"])
    return thresholds


def decisions(rows, thresholds):
    predicted = apply(rows, thresholds)
    for row in predicted:
        if not row["quality_available"]:
            row["score"] = -1.
        row["evaluated"] = row["quality_available"] and row["sound_threshold"] is not None
    return predicted


def summary(rows):
    return {"detection": counts(rows, 0.), "bootstrap_95": speaker_bootstrap(rows, 0.),
            "opportunities": len(rows), "evaluated_opportunities": sum(r["evaluated"] for r in rows),
            "errors_not_evaluated": sum(not r["evaluated"] and r["kind"] != "correct" for r in rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--device", default="cuda:1")
    args = p.parse_args()
    if args.output.exists():
        p.error("--output debe ser nuevo")
    protocol_path = HERE / "phonoryx_protocol.json"
    protocol = json.loads(protocol_path.read_text())
    assert protocol["repository_revision"] == REVISION and protocol["base_revision"] == BASE_REVISION
    dataset_protocol = json.loads((HERE / "protocol.json").read_text())
    source = Path("data/apr/runs/gop-validation-v2")
    source_report = json.loads((source / "report.json").read_text())
    assert not source_report["failures"] and source_report["protocol_sha256"] == sha256(HERE / "protocol.json")
    assert source_report["dataset_manifest_sha256"] == sha256(Path("data/apr/l2-arctic/manifest.json"))
    original = defaultdict(list)
    for line in (source / "units.jsonl").read_text().splitlines():
        row = json.loads(line)
        original[row["uid"]].append(row)
    utterances = json.loads((source / "utterances.json").read_text())
    assert len(utterances) == len(original) == 900
    torch.set_num_threads(4)
    engine = Phonoryx(args.device, protocol["variant"])
    args.output.mkdir(parents=True)
    rows, failures, inputs = [], [], []
    with (args.output / "utterances.jsonl").open("w") as stream:
        for index, u in enumerate(utterances):
            references = original[u["uid"]]
            assert [r["unit"] for r in references] == list(range(u["expected_phones"]))
            assert references[0]["speaker"] in dataset_protocol["speakers"]["validation"]
            path = Path("data/apr/l2-arctic/extracted") / u["uid"].split('/')[0]
            stem = u["uid"].split('/')[1]
            wav, transcript, annotation = path / "wav" / f"{stem}.wav", path / "transcript" / f"{stem}.txt", path / "annotation" / f"{stem}.TextGrid"
            assert sha256(wav) == u["audio_sha256"] and sha256(annotation) == u["annotation_sha256"]
            audio, rate = sf.read(wav, dtype="float32", always_2d=True)
            audio = audio.mean(axis=1)
            if rate != 16000:
                from scipy.signal import resample_poly
                import math
                divisor = math.gcd(rate, 16000)
                audio = resample_poly(audio, 16000 // divisor, rate // divisor)
            expected = [r["expected"] for r in references]
            try:
                result = engine.analyze(audio, transcript.read_text(), expected)
                assert result["reference"] == expected and len(result["units"]) == len(references)
                scores = [r["quality_score_0_2"] for r in result["units"]]
            except ValueError as error:
                result = {"error": str(error)}
                failures.append({"uid": u["uid"], "reason": str(error), "opportunities": len(references)})
                scores = [None] * len(references)
            stream.write(json.dumps({"uid": u["uid"], **result}, ensure_ascii=False) + "\n")
            inputs.append({"uid": u["uid"], "audio_sha256": sha256(wav), "text_sha256": sha256(transcript),
                           "annotation_sha256": sha256(annotation)})
            for ref, quality in zip(references, scores, strict=True):
                available = quality is not None and np.isfinite(quality) and 0 <= quality <= 2
                rows.append({**{k: ref[k] for k in ("uid", "unit", "speaker", "l1", "expected", "kind")},
                             "score": 2 - quality if available else -1., "quality_available": bool(available),
                             "diagnostic_available": False})
            if (index + 1) % 50 == 0:
                print(f"{index + 1}/900; fallos {len(failures)}", flush=True)
    assert len(rows) == source_report["units"]
    report = {"purpose": "pretrained_quality_to_error_detection_exploratory_validation_no_training",
              "date": datetime.now(timezone.utc).isoformat(), "command": [sys.executable, *sys.argv],
              "protocol": protocol, "protocol_sha256": sha256(protocol_path), "model_identity": engine.identity,
              "device": args.device, "source_report_sha256": sha256(source / "report.json"),
              "source_units_sha256": sha256(source / "units.jsonl"),
              "source_hashes": {name: sha256(HERE / name) for name in ("phonoryx.py", "evaluate_phonoryx.py", "calibrate.py", "metrics.py")},
              "utterances": len(utterances), "opportunities": len(rows), "failures": failures, "inputs": inputs,
              "policies": {}}
    with (args.output / "units.jsonl").open("w") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")
    for policy in protocol["policies"]:
        thresholds = predict(rows, policy, protocol)
        fitted, held_out, folds = decisions(rows, thresholds), [], {}
        for speaker in dataset_protocol["speakers"]["validation"]:
            train = [r for r in rows if r["speaker"] != speaker]
            th = predict(train, policy, protocol)
            held_out.extend(decisions([r for r in rows if r["speaker"] == speaker], th))
            folds[speaker] = {"training_speakers": sorted({r["speaker"] for r in train}), "thresholds": th}
        report["policies"][policy] = {"thresholds": thresholds, "in_sample": summary(fitted), "held_out": summary(held_out), "folds": folds,
            "by_l1": {l1: summary([r for r in held_out if r["l1"] == l1]) for l1 in sorted({r["l1"] for r in rows})}}
        (args.output / f"{policy}-held-out.jsonl").write_text("".join(json.dumps(r) + "\n" for r in held_out))
    _, _, curve = select_threshold([{**r, "free_disagreement": r["quality_available"]} for r in rows], gated=True)
    (args.output / "global-pr.json").write_text(json.dumps(curve, indent=2) + "\n")
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v["held_out"]["detection"] for k,v in report["policies"].items()}, indent=2))


if __name__ == "__main__":
    main()
