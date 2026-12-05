"""SPEC-01: comprobar audio → fonemas y guardar procedencia; no evalúa errores."""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf
import torch
from transformers import AutoFeatureExtractor, AutoModelForCTC, AutoTokenizer


MODEL_ID = "facebook/wav2vec2-xlsr-53-espeak-cv-ft"
REVISION = "2c733782da5604684829819a5eb744c193fe9398"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Directorio nuevo")
    parser.add_argument("--device", default="cuda:1")
    parser.add_argument("--repeats", type=int, default=3, help="Repeticiones tras la primera")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo para no sobrescribir resultados")
    if args.repeats < 1:
        parser.error("--repeats debe ser al menos 1")

    audio, original_rate = sf.read(args.audio, dtype="float32", always_2d=True)
    channels = audio.shape[1]
    audio = audio.mean(axis=1)
    if not np.isfinite(audio).all() or not 0.025 <= len(audio) / original_rate <= 30:
        parser.error("Se requiere audio finito de entre 0,025 y 30 segundos")
    if original_rate != 16000:
        divisor = math.gcd(original_rate, 16000)
        audio = resample_poly(audio, 16000 // divisor, original_rate // divisor)
    duration = len(audio) / 16000
    device = torch.device(args.device)
    if device.type == "cuda":
        if not torch.cuda.is_available():
            parser.error("CUDA no disponible; comprobar acceso o usar --device cpu")
        torch.cuda.set_device(device)

    torch.manual_seed(0)
    started = time.perf_counter()
    extractor = AutoFeatureExtractor.from_pretrained(MODEL_ID, revision=REVISION)
    # Solo decodificación: el tokenizador no ejecuta G2P sobre el texto esperado.
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=REVISION)
    model = AutoModelForCTC.from_pretrained(MODEL_ID, revision=REVISION).eval().to(device)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    load_seconds = time.perf_counter() - started
    inputs = extractor(audio, sampling_rate=16000, return_tensors="pt").to(device)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
        torch.cuda.reset_peak_memory_stats(device)

    seconds = []
    with torch.inference_mode():
        for _ in range(args.repeats + 1):
            started = time.perf_counter()
            logits = model(**inputs).logits
            if device.type == "cuda":
                torch.cuda.synchronize(device)
            seconds.append(time.perf_counter() - started)

    logits_array = logits[0].float().cpu().numpy()
    predicted_ids = logits.argmax(dim=-1)[0].tolist()
    transcription = tokenizer.decode(predicted_ids)
    args.output.mkdir(parents=True)
    logits_path = args.output / "logits.npz"
    np.savez_compressed(logits_path, logits=logits_array)
    (args.output / "vocab.json").write_text(
        json.dumps(tokenizer.get_vocab(), ensure_ascii=False, indent=2) + "\n"
    )
    driver = subprocess.run(
        ["nvidia-smi", "--query-gpu=index,name,driver_version,memory.total", "--format=csv,noheader"],
        capture_output=True, text=True, check=False,
    ) if device.type == "cuda" else None
    report = {
        "purpose": "technical_smoke_only_no_quality_claim",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "command": [sys.executable, *sys.argv],
        "script_sha256": sha256(__file__),
        "model": {"id": MODEL_ID, "revision": REVISION, "license_declared": "apache-2.0"},
        "input": {
            "path": str(args.audio), "sha256": sha256(args.audio),
            "original_rate_hz": original_rate, "original_channels": channels,
            "model_rate_hz": 16000, "duration_seconds": duration,
        },
        "environment": {
            "python": platform.python_version(), "platform": platform.platform(),
            "packages": {name: importlib.metadata.version(name) for name in
                         ["torch", "transformers", "huggingface-hub", "numpy", "scipy", "soundfile"]},
            "device": str(device), "torch_cuda": torch.version.cuda,
            "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else None,
            "driver_inventory": driver.stdout.strip() if driver else None,
        },
        "inference_dtype": str(next(model.parameters()).dtype),
        "transcription_ipa": transcription,
        "logits_shape": list(logits_array.shape),
        "logits_sha256": sha256(logits_path),
        "blank_id": model.config.pad_token_id,
        "timing": {
            "load_seconds_including_download_if_needed": load_seconds,
            "first_forward_seconds": seconds[0], "warm_forward_seconds": seconds[1:],
            "warm_median_rtf": statistics.median(seconds[1:]) / duration,
            "scope": "forward_only_excludes_preprocessing_decoding_and_serialization",
        },
        "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(device)
        if device.type == "cuda" else None,
        "limitations": [
            "Sin anotación fonética de referencia: no calcula PER, precisión ni recall.",
            "No implementa GOP, validez de anclas ni el adaptador productivo.",
            "Repeticiones técnicas: no son el estudio de latencia RNF-01.",
        ],
    }
    (args.output / "run.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"ipa": transcription, "run": str(args.output / "run.json")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
