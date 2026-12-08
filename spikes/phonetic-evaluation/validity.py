"""Validez experimental de anclas: silencio/texto/cobertura separados del error fonético.

Calibra solo en validación. Los negativos generados no sustituyen grabaciones
anotadas con B; el objetivo de falso inválido 1% es exploratorio, no un límite acordado.
"""

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf
import torch
from transformers import AutoFeatureExtractor, AutoModelForCTC

from evaluate import read_reference
from phonetics import PHONES, edit_alignment, greedy_decode, group_log_probs, score_phones
from smoke import MODEL_ID, REVISION, sha256


def features(logits, vocab, expected, audio, duration):
    logp = group_log_probs(logits, vocab)
    decoded = greedy_decode(logp)
    targets = [PHONES.index(p) for p in expected]
    aligned, _, _ = edit_alignment(targets, decoded)
    coverage = sum(a == b for a, b in zip(targets, aligned)) / len(targets)
    try:
        units, _, _ = score_phones(logp, expected, duration)
        posterior = float(np.mean([u["posterior_score"] for u in units]))
    except ValueError:
        posterior = 100.
    return {"rms": float(np.sqrt(np.mean(audio.astype(np.float64) ** 2))),
            "matched_phone_coverage": coverage, "mean_expected_posterior_nats": posterior,
            "duration_seconds": duration}


def validate_anchor(features, profile):
    values = [features[k] for k in ["rms", "matched_phone_coverage", "mean_expected_posterior_nats", "duration_seconds"]]
    if not all(math.isfinite(v) for v in values) or features["duration_seconds"] <= 0:
        return {"status": "invalid", "reason": "invalid_signal"}
    if features["rms"] < profile["min_rms"]:
        return {"status": "invalid", "reason": "insufficient_signal_energy"}
    if (features["matched_phone_coverage"] < profile["min_coverage"] or
            features["mean_expected_posterior_nats"] > profile["max_mean_posterior"]):
        return {"status": "invalid", "reason": "insufficient_text_support"}
    return {"status": "valid", "reason": None}


def measure(rows, profile):
    clean = [r for r in rows if r["label"] == "valid"]
    invalid = [r for r in rows if r["label"] == "invalid"]
    false_invalid = sum(validate_anchor(r, profile)["status"] == "invalid" for r in clean)
    false_valid = sum(validate_anchor(r, profile)["status"] == "valid" for r in invalid)
    return {"valid_denominator": len(clean), "invalid_denominator": len(invalid),
            "false_invalid": false_invalid, "false_valid": false_valid,
            "false_invalid_rate": false_invalid / len(clean) if clean else None,
            "false_valid_rate": false_valid / len(invalid) if invalid else None}


def calibrate(rows):
    valid = [r for r in rows if r["label"] == "valid"]
    invalid = [r for r in rows if r["label"] == "invalid"]
    best = None
    for rms in [1e-5, 1e-4, 1e-3]:
        for coverage in np.arange(0., .91, .05):
            for posterior in np.arange(.5, 10.1, .5):
                profile = {"min_rms": rms, "min_coverage": float(coverage), "max_mean_posterior": float(posterior)}
                # Vectorial para no evaluar Python cientos de miles de veces.
                def rejected(items):
                    a = np.array([[r[k] for k in ["rms", "matched_phone_coverage", "mean_expected_posterior_nats"]] for r in items])
                    return (a[:, 0] < rms) | (a[:, 1] < coverage) | (a[:, 2] > posterior)
                fi, fv = int(rejected(valid).sum()), int((~rejected(invalid)).sum())
                if fi / len(valid) <= .01:
                    key = (fv, fi, -posterior, coverage, -rms)
                    if best is None or key < best[0]:
                        best = (key, profile)
    if best is None:
        raise ValueError("No hay perfil con falso inválido <=1%; no se fuerza cumplimiento")
    return best[1]


def bootstrap_rates(rows, profile):
    speakers = sorted({r["speaker"] for r in rows})
    per_speaker = [measure([r for r in rows if r["speaker"] == s], profile) for s in speakers]
    values = np.array([[m[k] for k in ["false_invalid", "valid_denominator", "false_valid", "invalid_denominator"]] for m in per_speaker])
    rng = np.random.default_rng(20261205)
    samples = values[rng.integers(0, len(speakers), (2000, len(speakers)))].sum(axis=1)
    return {"unit": "speaker", "seed": 20261205, "repeats": 2000,
            "false_invalid_rate_95": list(np.quantile(samples[:, 0] / samples[:, 1], [.025, .975])),
            "false_valid_rate_95": list(np.quantile(samples[:, 2] / samples[:, 3], [.025, .975]))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/apr/l2-arctic"))
    parser.add_argument("--source", type=Path, default=Path("data/apr/runs/gop-validation-v2"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cuda:0")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    protocol = json.loads(Path(__file__).with_name("protocol.json").read_text())
    source_report = args.source / "report.json"
    if json.loads(source_report.read_text())["model"]["revision"] != REVISION:
        raise ValueError("La fuente no corresponde a la línea base")
    rows = []
    extractor = AutoFeatureExtractor.from_pretrained(MODEL_ID, revision=REVISION)
    model = AutoModelForCTC.from_pretrained(MODEL_ID, revision=REVISION).eval().to(args.device)
    for speaker in protocol["speakers"]["validation"]:
        annotations = sorted((args.root / "extracted" / speaker / "annotation").glob("*.TextGrid"))
        for i, annotation in enumerate(annotations):
            uid = f"{speaker}/{annotation.stem}"
            reference, _ = read_reference(annotation)
            expected = [r["expected"] for r in reference]
            path = annotation.parent.parent / "wav" / (annotation.stem + ".wav")
            audio, rate = sf.read(path, dtype="float32", always_2d=True)
            audio = audio.mean(axis=1)
            divisor = math.gcd(rate, 16000)
            audio = resample_poly(audio, 16000 // divisor, rate // divisor)
            duration = len(audio) / 16000
            with np.load(Path("data/apr/logits/w2v2-base") / (uid + ".npz"), allow_pickle=False) as saved:
                if str(saved["audio_sha256"]) != sha256(path) or str(saved["revision"]) != REVISION:
                    raise ValueError(f"Caché incompatible: {uid}")
                logits, vocab = saved["logits"], json.loads(str(saved["vocab"]))
            base = {"uid": uid, "speaker": speaker, "l1": protocol["validation_l1"][speaker],
                    "source_audio_sha256": sha256(path), "contains_pronunciation_errors": any(r["kind"] != "correct" for r in reference)}
            rows.append({**base, "case": "original", "label": "valid",
                         **features(logits, vocab, expected, audio, duration)})
            if i >= 20:
                continue
            other, _ = read_reference(annotations[(i + 37) % len(annotations)])
            other_expected = [r["expected"] for r in other]
            if other_expected == expected:
                raise ValueError("El negativo de texto distinto debe tener otra referencia")
            rows.append({**base, "case": "different_text", "label": "invalid",
                         "requested_reference": annotations[(i + 37) % len(annotations)].stem,
                         **features(logits, vocab, other_expected, audio, duration)})
            generated = {"silence": np.zeros_like(audio), "truncated_25_percent": audio[:len(audio) // 4]}
            rng = np.random.default_rng(20261205 + i)
            generated["noise_only"] = rng.normal(0, .02, size=len(audio)).astype(np.float32)
            # Voz con ruido: caso de estrés sin etiqueta humana de evaluabilidad.
            generated["speech_noise_0db"] = audio + rng.normal(0, np.std(audio), size=len(audio)).astype(np.float32)
            for name, signal in generated.items():
                inputs = extractor(signal, sampling_rate=16000, return_tensors="pt").to(args.device)
                with torch.inference_mode():
                    generated_logits = model(**inputs).logits[0].float().cpu().numpy()
                rows.append({**base, "case": name, "label": "unlabeled" if name == "speech_noise_0db" else "invalid",
                             **features(generated_logits, vocab, expected, signal, len(signal) / 16000)})
        print(f"{speaker}: originales y 20 casos por transformación", flush=True)
    profile = calibrate(rows)
    labeled = [r for r in rows if r["label"] != "unlabeled"]
    folds, held_out = {}, []
    for speaker in protocol["speakers"]["validation"]:
        fit = calibrate([r for r in labeled if r["speaker"] != speaker])
        test = [r for r in labeled if r["speaker"] == speaker]
        folds[speaker] = {"profile": fit, "metrics": measure(test, fit)}
        held_out.extend([{**r, "predicted_invalid": validate_anchor(r, fit)["status"] == "invalid"} for r in test])
    args.output.mkdir(parents=True)
    report = {"purpose": "synthetic_validity_calibration_not_product_acceptance", "date": datetime.now(timezone.utc).isoformat(),
        "command": [sys.executable, *sys.argv], "script_sha256": sha256(__file__),
        "source_report_sha256": sha256(source_report),
        "model": {"id": MODEL_ID, "revision": REVISION}, "augmentation": "first 20 utterances per validation speaker; truncate to first 25%; seed 20261205+i",
        "profile": profile, "metrics": measure(labeled, profile), "bootstrap_95": bootstrap_rates(labeled, profile), "leave_one_speaker_out": folds,
        "by_case": {case: measure([r for r in labeled if r["case"] == case], profile)
                    for case in sorted({r["case"] for r in labeled})},
        "valid_with_pronunciation_errors": measure([r for r in labeled if r["label"] == "valid" and r["contains_pronunciation_errors"]], profile),
        "noisy_speech_unlabeled": {"count": 120, "accepted": sum(validate_anchor(r, profile)["status"] == "valid" for r in rows if r["label"] == "unlabeled")},
        "limitations": ["Negativos sintéticos, sin anotación de micrófono/anclas reales con B.",
            "1% es un objetivo técnico exploratorio, no un umbral de aceptación acordado.",
            "No se usa la cantidad de errores fonéticos como motivo de invalidez."]}
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "features.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(json.dumps({"profile": profile, "metrics": report["metrics"], "by_case": report["by_case"]}, indent=2))


if __name__ == "__main__":
    main()
