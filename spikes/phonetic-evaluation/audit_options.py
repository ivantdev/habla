"""Audita captura, decodificación y representación sin modificar la demo ni calibrar confianza.

Los archivos generados son locales/ignorados. Una lectura asumida correcta no es
anotación humana ni un benchmark; no se selecciona automáticamente configuración.
"""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys

import numpy as np
import soundfile as sf

from decoding import prefix_beam
from phonetics import edit_alignment
from recognition import SPECIAL, compare_reference, ctc_symbols, normalized_atoms
from smoke import sha256
from web_demo import DEMO_MODELS, Engine, decode_audio, reference
from xeus import DIPHTHONGS


AFFRICATES = {"CH": ["T", "SH"], "JH": ["D", "ZH"]}


def expand_affricates(atoms):
    return [part for atom in atoms for part in AFFRICATES.get(atom, [atom])]


def representation_comparison(phones, symbols):
    """Candidato v3: solo elimina dependencia del tokenizador para africadas."""
    expected = expand_affricates([a for p in phones for a in DIPHTHONGS.get(p, [p])])
    observed = expand_affricates(normalized_atoms(symbols))
    _, _, distance = edit_alignment(expected, observed)
    return {"normalization_version": "candidate-v3-split-affricates", "distance": distance,
            "reference_units": len(expected), "distance_rate": distance / len(expected)}


def audio_variants(audio):
    rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
    peak = float(np.max(np.abs(audio)))
    # No denoising ni filtrado que puedan modificar fricación/sonoridad.
    gain = min(.08 / max(rms, 1e-9), .95 / max(peak, 1e-9))
    window = 320
    padded = np.pad(audio, (0, (-len(audio)) % window))
    energy = np.sqrt(np.mean(padded.reshape(-1, window) ** 2, axis=1))
    active = np.flatnonzero(energy > max(.003, rms * .05))
    start, end = (max(0, int(active[0]) * window - 3200),
                  min(len(audio), (int(active[-1]) + 1) * window + 3200)) if len(active) else (0, len(audio))
    variants = {"original": audio, "gain_only": (audio * gain).astype(np.float32),
                "boundary_trim_200ms": audio[start:end]}
    return variants, {"rms": rms, "peak": peak,
                      "samples_abs_ge_0999": int(np.sum(np.abs(audio) >= .999)),
                      "gain_multiplier": gain, "trim_start_seconds": start / 16000,
                      "trim_end_seconds": end / 16000,
                      "trim_method": "20ms RMS > max(.003, original_rms*.05), 200ms margin; not a speech VAD"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--text", required=True)
    parser.add_argument("--device", default="cuda:1")
    parser.add_argument("--models", nargs="+", choices=DEMO_MODELS, default=list(DEMO_MODELS))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    expected = reference(args.text)
    if not expected["phones"]:
        parser.error("Referencia no mapeada")
    audio = decode_audio(args.audio.read_bytes())
    variants, quality = audio_variants(audio)
    args.output.mkdir(parents=True)
    rows = []
    for key in dict.fromkeys(args.models):
        engine = Engine(args.device, key)
        inverse = {i: s for s, i in engine.vocab.items()}
        for name, samples in variants.items():
            logits = engine.infer(samples)
            pcm_hash = hashlib.sha256(samples.astype("<f4").tobytes()).hexdigest()
            np.savez_compressed(args.output / f"{key}-{name}.npz", logits=logits,
                                vocab=json.dumps(engine.vocab), blank_id=engine.blank_id,
                                revision=engine.config["revision"], audio_sha256_pcm16k=pcm_hash)
            for width in [0, 8, 32]:
                if width:
                    candidates = prefix_beam(logits, engine.blank_id, width=width, frame_topk=20)
                    ids = candidates[0][0]
                    symbols = [inverse[i] for i in ids if inverse[i] not in SPECIAL]
                else:
                    symbols = ctc_symbols(logits, engine.vocab, engine.blank_id)
                row = {"model_key": key, **engine.config, "audio_variant": name,
                       "audio_sha256_pcm16k": pcm_hash, "duration_seconds": len(samples) / 16000,
                       "decoder": "greedy" if not width else f"prefix-beam-{width}-top20-noLM",
                       "observed_symbols": symbols, "observed_ipa": " ".join(symbols),
                       "current_v2": compare_reference(expected["phones"], symbols),
                       "candidate_v3": representation_comparison(expected["phones"], symbols)}
                rows.append(row)
                print(key, name, row["decoder"], row["current_v2"]["distance"], flush=True)
        del engine
    for name, samples in variants.items():
        sf.write(args.output / f"{name}.wav", samples, 16000, subtype="FLOAT")
    report = {"purpose": "single_speaker_exploration_assuming_correct_reading_not_accuracy_or_confidence",
              "date": datetime.now(timezone.utc).isoformat(), "command": [sys.executable, *sys.argv],
              "device": args.device, "audio_file_sha256": sha256(args.audio), "reference": expected,
              "audio_quality": quality, "rows": rows,
              "python_version": platform.python_version(),
              "packages": {p: version(p) for p in ["torch", "transformers", "numpy", "scipy", "soundfile"]},
              "environment_lock_sha256": sha256(Path(__file__).with_name("requirements.lock")),
              "source_hashes": {p.name: sha256(p) for p in Path(__file__).parent.glob("*.py")},
              "limitations": ["No human phonetic annotation or intelligibility label.",
                              "One speaker/utterance, exploratory configurations; no final test used.",
                              "Gain and trim are separate conditions, not cumulative.",
                              "No text/lexicon/LM in acoustic decoding; scores are not confidence.",
                              "Candidate v3 changes denominator for affricates; not published demo scores."]}
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
