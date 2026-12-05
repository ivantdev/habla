"""SPEC-01: wav2vec2 → alineación CTC/GOP → métricas de validación L2-ARCTIC."""

import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
import math
from pathlib import Path
import sys
import time

import numpy as np
from praatio import textgrid
from scipy.signal import resample_poly
import soundfile as sf
import torch
from transformers import AutoFeatureExtractor, AutoModelForCTC, AutoTokenizer

from metrics import summarize
from phonetics import PHONE_IPA, SILENCE, group_log_probs, parse_annotation, score_phones
from smoke import MODEL_ID, REVISION, sha256


MODELS = {
    "w2v2-base": {"id": MODEL_ID, "revision": REVISION, "inventory": "ipa", "alias": {}, "license": "Apache-2.0"},
    "w2v2-lv60": {"id": "facebook/wav2vec2-lv-60-espeak-cv-ft",
                  "revision": "ae45363bf3413b374fecd9dc8bc1df0e24c3b7f4", "inventory": "ipa", "alias": {}, "license": "Apache-2.0"},
    "huper": {"id": "huper29/huper_recognizer", "revision": "05884d75879e7d124a6fb4216d09e3d9d1058879",
              "inventory": "arpabet", "alias": {"AO": "AA"}, "license": "MIT"},
    "xeus": {"id": "changelinglab/PhoneticXeus", "revision": "ed64f14aeb0e903a80a825cf67a079aa8f93d3ac",
             "inventory": "xeus", "alias": {}, "license": "CC-BY-NC-SA-4.0"},
}


def read_reference(path):
    tg = textgrid.openTextgrid(str(path), includeEmptyIntervals=True, reportingMode="error")
    units, insertions = [], []
    for entry in tg.getTier("phones").entries:
        unit = {**parse_annotation(entry.label), "human_start_ms": round(entry.start * 1000),
                "human_end_ms": round(entry.end * 1000), "original_label": entry.label}
        if unit["kind"] == "insertion":
            insertions.append(unit)
        elif unit["expected"] not in SILENCE:
            if unit["expected"] not in PHONE_IPA:
                raise ValueError(f"Fonema esperado sin mapear: {path}: {entry.label}")
            units.append(unit)
    return units, insertions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/apr/l2-arctic"))
    parser.add_argument("--output", type=Path, required=True, help="Directorio nuevo")
    parser.add_argument("--model", choices=MODELS, default="w2v2-base")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--device", default="cuda:1")
    parser.add_argument("--cached-only", action="store_true")
    args = parser.parse_args()
    config = MODELS[args.model]
    model_id, revision = config["id"], config["revision"]
    args.cache = args.cache or Path("data/apr/logits") / args.model
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    protocol_path = Path(__file__).with_name("protocol.json")
    protocol = json.loads(protocol_path.read_text())
    manifest = json.loads((args.root / "manifest.json").read_text())
    if manifest["protocol_sha256"] != sha256(protocol_path):
        parser.error("El manifiesto no corresponde al protocolo vigente")
    device = torch.device(args.device)
    model = extractor = vocab = None
    if not args.cached_only:
        if device.type == "cuda":
            torch.cuda.set_device(device)
        torch.manual_seed(0)
        if args.model == "xeus":
            from xeus import load_xeus
            model, vocab = load_xeus(device)
        else:
            extractor = AutoFeatureExtractor.from_pretrained(model_id, revision=revision)
            tokenizer = AutoTokenizer.from_pretrained(model_id, revision=revision)
            vocab = tokenizer.get_vocab()
            model = AutoModelForCTC.from_pretrained(model_id, revision=revision).eval().to(device)
    args.cache.mkdir(parents=True, exist_ok=True)
    args.output.mkdir(parents=True)
    all_units, utterances, failures = [], [], []
    started = time.perf_counter()
    with (args.output / "units.jsonl").open("w") as units_file:
        for speaker in protocol["speakers"]["validation"]:
            paths = sorted((args.root / "extracted" / speaker / "annotation").glob("*.TextGrid"))
            if len(paths) != 150:
                raise ValueError(f"Faltan anotaciones de {speaker}")
            for index, annotation in enumerate(paths):
                uid = f"{speaker}/{annotation.stem}"
                references, reference_insertions = read_reference(annotation)
                audio_path = annotation.parent.parent / "wav" / (annotation.stem + ".wav")
                audio_hash = sha256(audio_path)
                cache_path = args.cache / speaker / (annotation.stem + ".npz")
                if cache_path.exists():
                    with np.load(cache_path, allow_pickle=False) as saved:
                        if str(saved["audio_sha256"]) != audio_hash or str(saved["revision"]) != revision:
                            raise ValueError(f"Caché incompatible: {uid}")
                        logits = saved["logits"]
                        duration = float(saved["duration"])
                        current_vocab = json.loads(str(saved["vocab"]))
                else:
                    if args.cached_only:
                        raise ValueError(f"Falta caché: {uid}")
                    audio, rate = sf.read(audio_path, dtype="float32", always_2d=True)
                    audio = audio.mean(axis=1)
                    duration = len(audio) / rate
                    if rate != 16000:
                        divisor = math.gcd(rate, 16000)
                        audio = resample_poly(audio, 16000 // divisor, rate // divisor)
                    inputs = ({"input_values": torch.from_numpy(audio).to(device)} if args.model == "xeus" else
                              extractor(audio, sampling_rate=16000, return_tensors="pt").to(device))
                    with torch.inference_mode():
                        logits = model(**inputs).logits[0].float().cpu().numpy()
                    current_vocab = vocab
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    np.savez_compressed(cache_path, logits=logits, duration=duration,
                                        audio_sha256=audio_hash, revision=revision,
                                        vocab=json.dumps(vocab, ensure_ascii=False))
                try:
                    if args.model == "xeus":
                        from xeus import score_xeus
                        scores, predicted_insertions, distance, reference_tokens = score_xeus(
                            logits, current_vocab, [r["expected"] for r in references], duration)
                    else:
                        scores, predicted_insertions, distance = score_phones(
                            group_log_probs(logits, current_vocab, config["inventory"]),
                            [r["expected"] for r in references], duration, config["alias"])
                        reference_tokens = len(references)
                except ValueError as error:
                    failures.append({"uid": uid, "reason": str(error), "units": len(references)})
                    continue
                for i, (reference, score) in enumerate(zip(references, scores, strict=True)):
                    row = {"uid": uid, "unit": i, "speaker": speaker,
                           "l1": protocol["validation_l1"][speaker], **score,
                           "kind": reference["kind"], "reference_observed": config["alias"].get(reference["observed"], reference["observed"]),
                           "human_start_ms": reference["human_start_ms"],
                           "human_end_ms": reference["human_end_ms"],
                           "original_label": reference["original_label"]}
                    all_units.append(row)
                    units_file.write(json.dumps(row, ensure_ascii=False) + "\n")
                utterances.append({"uid": uid, "audio_sha256": audio_hash,
                                   "annotation_sha256": sha256(annotation), "duration": duration,
                                   "expected_phones": len(references), "free_edit_distance": distance,
                                   "recognition_reference_tokens": reference_tokens,
                                   "reference_insertions": len(reference_insertions),
                                   "predicted_insertions": len(predicted_insertions)})
                if (index + 1) % 25 == 0:
                    print(f"{speaker}: {index + 1}/150; {time.perf_counter() - started:.1f}s", flush=True)
    (args.output / "utterances.json").write_text(json.dumps(utterances, indent=2) + "\n")
    summary = summarize(all_units)
    for name, result in summary.items():
        curve = result.pop("curve")
        (args.output / (name + "-pr.json")).write_text(json.dumps(curve, indent=2) + "\n")
    report = {"purpose": "validation_calibration_not_test_or_pedagogical_acceptance",
              "date": datetime.now(timezone.utc).isoformat(), "command": [sys.executable, *sys.argv],
              "protocol_sha256": sha256(protocol_path), "model": config,
              "source_hashes": {p.name: sha256(p) for p in Path(__file__).parent.glob("*.py")},
              "dataset_manifest_sha256": sha256(args.root / "manifest.json"),
              "packages": {p: importlib.metadata.version(p) for p in
                           ["torch", "transformers", "praatio", "numpy", "scipy", "soundfile"]},
              "device": args.device, "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" and not args.cached_only else None,
              "elapsed_seconds_inference_and_scoring": time.perf_counter() - started,
              "utterances": len(utterances), "units": len(all_units), "failures": failures,
              "reference_insertions_separate": sum(u["reference_insertions"] for u in utterances),
              "free_error_rate_including_insertions": sum(u["free_edit_distance"] for u in utterances) / sum(u["recognition_reference_tokens"] for u in utterances),
              "recognition_unit": "IPA atoms; not comparable to ARPAbet PER" if args.model == "xeus" else "ARPAbet phones",
              "results": summary}
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({name: {"threshold": r["threshold"], **r["metrics"]} for name, r in summary.items()}, indent=2))


if __name__ == "__main__":
    main()
