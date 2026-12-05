"""Recalcula GOP sin alineación usando logits ya obtenidos: no vuelve a inferir audio."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import numpy as np
import torch

from ctc_gop import alignment_free_gop
from evaluate import MODELS
from metrics import summarize
from phonetics import PHONES, group_log_probs
from smoke import sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", choices=[m for m in MODELS if m != "xeus"], default="w2v2-base")
    parser.add_argument("--device", default="cuda:0")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    config = MODELS[args.model]
    source = json.loads((args.input / "report.json").read_text())
    if source["model"]["revision"] != config["revision"]:
        parser.error("El resultado de entrada corresponde a otro modelo")
    utterances = json.loads((args.input / "utterances.json").read_text())
    by_uid = {}
    for line in (args.input / "units.jsonl").read_text().splitlines():
        row = json.loads(line)
        by_uid.setdefault(row["uid"], []).append(row)
    args.output.mkdir(parents=True)
    rows = []
    started = time.perf_counter()
    for index, utterance in enumerate(utterances):
        uid = utterance["uid"]
        units = by_uid[uid]
        with np.load(Path("data/apr/logits") / args.model / (uid + ".npz"), allow_pickle=False) as cached:
            if str(cached["revision"]) != config["revision"] or str(cached["audio_sha256"]) != utterance["audio_sha256"]:
                raise ValueError(f"Caché incompatible: {uid}")
            logp = group_log_probs(cached["logits"], json.loads(str(cached["vocab"])), config["inventory"])
        targets = [PHONES.index(config["alias"].get(r["expected"], r["expected"])) for r in units]
        scores, hypotheses = alignment_free_gop(logp, targets, args.device)
        for unit, score, hypothesis, target in zip(units, scores, hypotheses, targets, strict=True):
            row = {**unit, "aligned_gop_score": unit["score"], "score": max(0., score),
                         "observed": PHONES[hypothesis] if hypothesis else "SIL",
                         "free_disagreement": hypothesis != target}
            row.pop("posterior_score", None)
            rows.append(row)
        if (index + 1) % 50 == 0:
            print(f"{index + 1}/{len(utterances)}; {time.perf_counter() - started:.1f}s", flush=True)
    results = summarize(rows)
    for name, result in results.items():
        (args.output / (name + "-pr.json")).write_text(json.dumps(result.pop("curve"), indent=2) + "\n")
    with (args.output / "units.jsonl").open("w") as output:
        for row in rows:
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
    report = {**source, "date": datetime.now(timezone.utc).isoformat(),
              "scoring_method": "GOP-CTC-AF-SD; exact enumeration of single substitution or deletion",
              "source_report_sha256": sha256(args.input / "report.json"),
              "rescore_hashes": {p: sha256(Path(__file__).with_name(p)) for p in ["ctc_gop.py", "rescore_ctc.py", "metrics.py", "phonetics.py"]},
              "rescore_device": args.device, "rescore_gpu": torch.cuda.get_device_name(torch.device(args.device)) if args.device.startswith("cuda") else None,
              "rescore_seconds": time.perf_counter() - started,
              "results": results}
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: {"threshold": v["threshold"], **v["metrics"]} for k, v in results.items()}, indent=2))


if __name__ == "__main__":
    main()
