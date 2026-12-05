"""GOP en los tramos reconocidos libremente: evita forzar un pico del sonido esperado.

Exploratorio, sin clasificador. Referencia y decodificación se alinean por edición;
las etiquetas/intervalos humanos no participan en el cálculo.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import numpy as np

from evaluate import MODELS
from metrics import summarize
from phonetics import PHONES, edit_alignment, group_log_probs
from smoke import sha256


def free_scores(logp, units, aliases, duration):
    frame_ids = logp.argmax(axis=1)
    segments, phones = [], []
    for t, phone in enumerate(frame_ids):
        if phone:
            if t == 0 or phone != frame_ids[t - 1]:
                segments.append([])
                phones.append(int(phone))
            segments[-1].append(t)
    targets = [PHONES.index(aliases.get(row["expected"], row["expected"])) for row in units]
    _, _, _, positions = edit_alignment(targets, phones, return_positions=True)
    result = []
    for row, target, position in zip(units, targets, positions, strict=True):
        if position is None:
            # Sin segmento observado: conservar GOP posterior del alineamiento,
            # no inventar una puntuación infinita por el mero resultado de edición.
            result.append({**row, "score": row["posterior_score"], "observed": "SIL",
                           "free_disagreement": True})
            continue
        frames = np.array(segments[position])
        expected = logp[frames, target]
        observed = phones[position]
        result.append({**row, "score": float(np.mean(logp[frames, observed] - expected)),
            "posterior_score": float(-np.mean(expected)), "observed": PHONES[observed],
            "free_disagreement": observed != target,
            "start_ms": round(frames[0] * duration / len(logp) * 1000),
            "end_ms": round((frames[-1] + 1) * duration / len(logp) * 1000)})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", choices=[m for m in MODELS if m != "xeus"], default="w2v2-base")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    config = MODELS[args.model]
    source = json.loads((args.input / "report.json").read_text())
    if source["model"]["revision"] != config["revision"]:
        parser.error("Modelo de entrada incompatible")
    units = {}
    for line in (args.input / "units.jsonl").read_text().splitlines():
        row = json.loads(line)
        units.setdefault(row["uid"], []).append(row)
    rows = []
    for utterance in json.loads((args.input / "utterances.json").read_text()):
        uid = utterance["uid"]
        with np.load(Path("data/apr/logits") / args.model / (uid + ".npz"), allow_pickle=False) as saved:
            if str(saved["revision"]) != config["revision"] or str(saved["audio_sha256"]) != utterance["audio_sha256"]:
                raise ValueError(f"Caché incompatible: {uid}")
            logp = group_log_probs(saved["logits"], json.loads(str(saved["vocab"])), config["inventory"])
        rows.extend(free_scores(logp, units[uid], config["alias"], utterance["duration"]))
    results = summarize(rows)
    args.output.mkdir(parents=True)
    for name, result in results.items():
        (args.output / (name + "-pr.json")).write_text(json.dumps(result.pop("curve"), indent=2) + "\n")
    with (args.output / "units.jsonl").open("w") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    report = {**source, "scoring_method": "GOP at free-decoded segments; forced posterior fallback for deletions",
        "date": datetime.now(timezone.utc).isoformat(), "rescore_command": [sys.executable, *sys.argv],
        "source_report_sha256": sha256(args.input / "report.json"),
        "rescore_hashes": {p: sha256(Path(__file__).with_name(p)) for p in ["rescore_free.py", "phonetics.py", "metrics.py"]},
        "results": results}
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: {"threshold": v["threshold"], **v["metrics"]} for k, v in results.items()}, indent=2))


if __name__ == "__main__":
    main()
