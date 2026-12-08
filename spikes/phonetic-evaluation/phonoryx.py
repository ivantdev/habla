"""Inferencia con pesos publicados de Phonoryx; no entrena ningún componente.

Adaptación por palabra de su benchmark de frases (MIT, zhihz/Phonoryx).
Las fronteras se obtienen del texto/diccionario, nunca de tiempos humanos.
"""

import json
from pathlib import Path
import re
import subprocess
import time

import numpy as np
import torch

from phonetics import PHONE_IPA, edit_alignment
from smoke import sha256


VENDOR = Path("data/apr/vendor/phonoryx")
REVISION = "e875968163e20fd411415ae31d90afed6c31f143"
BASE = Path("data/apr/phonoryx-model/SenseVoiceSmall")
BASE_REVISION = "3847d57b6bdf2dd8875cb1508d2af43d80a16bf7"


def word_reference(text, dictionary, canonical=None):
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text)
    phones, owners = [], []
    for i, word in enumerate(words):
        entries = dictionary.get(word.lower())
        if not entries:
            raise ValueError(f"Palabra sin referencia CMUdict: {word}")
        part = [re.sub(r"[012]$", "", p) for p in entries[0]]
        phones.extend(part)
        owners.extend([i] * len(part))
    if not phones:
        raise ValueError("Referencia vacía")
    expected = phones if canonical is None else list(canonical)
    _, _, distance, positions = edit_alignment(expected, phones, return_positions=True)
    mapping = [None if p is None else owners[p] for p in positions]
    # Una frontera ambigua queda sin puntuación supervisada, conservando la unidad.
    for i, owner in enumerate(mapping):
        if owner is None:
            left = next((mapping[j] for j in range(i - 1, -1, -1) if mapping[j] is not None), None)
            right = next((mapping[j] for j in range(i + 1, len(mapping)) if mapping[j] is not None), None)
            if left == right and left is not None:
                mapping[i] = left
    return words, expected, mapping, distance


class Phonoryx:
    def __init__(self, device="cuda:1", variant="context-v1"):
        from sensevoice_pron.encoder import SenseVoiceEncoder
        from sensevoice_pron.phone_ctc import PhoneCTC
        from sensevoice_pron.context_scorer import ContextScorer
        from sensevoice_pron.temporal_scorer import TemporalScorer
        from sensevoice_pron.g2p import PHONES

        if variant not in {"context-v1", "temporal-v2b"}:
            raise ValueError("Variante desconocida")
        actual = subprocess.run(["git", "-C", str(VENDOR), "rev-parse", "HEAD"],
                                capture_output=True, text=True, check=True).stdout.strip()
        if actual != REVISION:
            raise ValueError("Revisión Phonoryx incompatible")
        manifest = json.loads((VENDOR / "assets/research-heads/manifest.json").read_text())
        root = VENDOR / "assets/research-heads"
        for name, digest in manifest["files"].items():
            if sha256(root / name) != digest:
                raise ValueError("Pesos publicados incompatibles")
        provenance = json.loads((BASE / "provenance.json").read_text())
        if provenance["revision"] != BASE_REVISION:
            raise ValueError("Base incompatible")
        for name, digest in provenance["sha256"].items():
            if sha256(BASE / name) != digest:
                raise ValueError("Base modificada")
        phone = torch.load(root / "pilot-phone.pt", weights_only=True, map_location="cpu")
        scorer = torch.load(root / f"{variant}.pt", weights_only=True, map_location="cpu")
        if phone["phones"] != PHONES or scorer["phones"] != PHONES or phone["base_revision"] != BASE_REVISION or scorer["phone_checkpoint_sha256"] != manifest["files"]["pilot-phone.pt"]:
            raise ValueError("Inventario/checkpoint incompatible")
        self.encoder = SenseVoiceEncoder(BASE, device, phone["lfr_n"])
        self.head = PhoneCTC().eval()
        self.head.load_state_dict(phone["state_dict"], strict=True)
        self.scorer = (ContextScorer() if variant == "context-v1" else TemporalScorer()).eval()
        self.scorer.load_state_dict(scorer["state_dict"], strict=True)
        self.mean = np.array(scorer["feature_mean"], dtype=np.float32)
        self.std = np.array(scorer["feature_std"], dtype=np.float32)
        if not np.isfinite(self.mean).all() or not np.isfinite(self.std).all() or np.any(self.std <= 0):
            raise ValueError("Normalización inválida")
        self.variant = variant
        self.identity = {"repository_revision": REVISION, "base_revision": BASE_REVISION,
                         "head_sha256": manifest["files"]["pilot-phone.pt"],
                         "scorer_sha256": manifest["files"][f"{variant}.pt"]}

    @torch.inference_mode()
    def analyze(self, audio, text, canonical=None):
        from sensevoice_pron.aligner import align, greedy_decode
        from sensevoice_pron.context_scorer import context_features
        from sensevoice_pron.temporal_scorer import temporal_features
        from sensevoice_pron.g2p import dictionary, encode, PHONES

        started = time.perf_counter()
        words, expected, mapping, distance = word_reference(text, dictionary(), canonical)
        target = encode(expected)
        if audio.ndim != 1 or not np.isfinite(audio).all() or not .25 <= len(audio) / 16000 <= 30:
            raise ValueError("Audio PCM 16 kHz inválido")
        if float(np.sqrt(np.mean(audio.astype(np.float64) ** 2))) < .001:
            raise ValueError("Señal insuficiente")
        # Mismo frontend, CMVN y cuatro prompts que el encoder publicado; PCM en memoria.
        x = torch.from_numpy(audio.copy())
        features, lengths = self.encoder.frontend(x[None], torch.tensor([len(x)]))
        device = self.encoder.device
        model = self.encoder.model
        prompts = model.embed(torch.tensor([[model.lid_dict["en"], 1, 2, model.textnorm_dict["woitn"]]], device=device))
        hidden, out_lengths = model.encoder(torch.cat([prompts, features.to(device)], 1), lengths.to(device) + 4)
        hidden = hidden[0, 4:int(out_lengths[0])].cpu()
        lp = self.head(hidden).numpy()
        spans = align(lp, target).spans
        if self.variant == "context-v1":
            acoustic, _ = context_features(lp, spans, self.encoder.frame_ms)
        else:
            acoustic, _ = temporal_features(lp, spans, self.encoder.frame_ms, hidden)
        values = [None] * len(expected)
        word_scores = []
        for owner, word in enumerate(words):
            indices = [i for i, m in enumerate(mapping) if m == owner]
            if not indices:
                word_scores.append({"word": word, "quality_score_0_10": None})
                continue
            out = self.scorer(torch.from_numpy((acoustic[indices] - self.mean) / self.std)[None],
                              torch.tensor([target[i] for i in indices])[None], torch.tensor([len(indices)]))
            for i, value in zip(indices, (out[0][0] * 2).tolist(), strict=True):
                values[i] = value
            word_scores.append({"word": word, "quality_score_0_10": float(out[1][0]) * 10})
        duration_ms = len(audio) / 16
        units = [{"unit": i, "expected": p, "word": None if mapping[i] is None else words[mapping[i]],
                  "quality_score_0_2": values[i], "diagnostic_available": False,
                  "start_ms": min(s.start * self.encoder.frame_ms, duration_ms),
                  "end_ms": min(s.end * self.encoder.frame_ms, duration_ms)}
                 for i, (p, s) in enumerate(zip(expected, spans, strict=True))]
        symbols = [PHONE_IPA[PHONES[p]][0] for p in greedy_decode(lp)]
        return {"model_identity": self.identity, "variant": self.variant, "units": units,
                "word_scores": word_scores, "reference": expected, "word_reference_edit_distance": distance,
                "observed_symbols": symbols, "observed_ipa": " ".join(symbols),
                "elapsed_seconds": time.perf_counter() - started,
                "status": "pretrained_quality_scores_not_calibrated_error_probabilities"}
