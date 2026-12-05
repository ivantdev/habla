"""Carga fijada y proyección explícita del inventario atómico de PhoneticXEUS."""

import importlib
import json
from pathlib import Path
import sys

import numpy as np
from safetensors.torch import load_file
from scipy.special import logsumexp
import torch

from phonetics import PHONE_IPA, edit_alignment, forced_align, greedy_decode


XEUS_ID = "changelinglab/PhoneticXeus"
XEUS_REVISION = "ed64f14aeb0e903a80a825cf67a079aa8f93d3ac"
DIPHTHONGS = {"AW": ["A", "UH"], "AY": ["A", "IH"], "EY": ["E", "IH"],
              "OW": ["O", "UH"], "OY": ["AO", "IH"]}
GROUPS = {p: list(variants) for p, variants in PHONE_IPA.items() if p not in DIPHTHONGS}
GROUPS.update({"A": ["a"], "E": ["e", "eː"], "O": ["o", "oː"]})
GROUPS["K"] += ["kʰ"]
GROUPS["P"] += ["pʰ"]
GROUPS["T"] += ["tʰ"]
GROUPS["CH"] += ["t͡ʃ", "t͡ʃʰ"]
GROUPS["JH"] += ["d͡ʒ"]
GROUPS["ER"] += ["ə˞", "ɜ˞"]
GROUPS["L"] += ["l̴"]
LABELS = ["<blank>", *GROUPS, "<other>"]


def load_xeus(device):
    from huggingface_hub import snapshot_download

    root = Path("data/apr/vendor/phoneticxeus") / XEUS_REVISION
    snapshot_download(XEUS_ID, revision=XEUS_REVISION, local_dir=root,
                      allow_patterns=["*.py", "*.json", "*.yaml", "README.md", "model.safetensors"])
    root = root.resolve()
    # El wrapper upstream descarga pxeus de main si recibe un ID remoto. La ruta
    # local evita ese código flotante. Carga estricta evita inicialización parcial.
    sys.path.insert(0, str(root.parent))
    config_class = importlib.import_module(root.name + ".configuration_phoneticxeus").PhoneticXeusConfig
    model_class = importlib.import_module(root.name + ".modeling_phoneticxeus").PhoneticXeusModel
    config = config_class.from_json_file(root / "config.json")
    config._name_or_path = str(root)
    model = model_class(config)
    model.load_state_dict(load_file(str(root / "model.safetensors")), strict=True)
    encoder = model.model.encoder
    if not encoder.interctc_use_conditioning or list(encoder.interctc_layer_idx) != [4, 8, 12]:
        raise ValueError("Autocondicionamiento XEUS ausente/incompatible")
    return model.eval().to(device), json.loads((root / "ipa_vocab.json").read_text())


def atomic_log_probs(logits, vocab):
    logp = logits - logsumexp(logits, axis=1, keepdims=True)
    groups = [[vocab[p] for p in ["<blank>", "<sos>", "<eos>"]]]
    groups += [[vocab[p] for p in variants if p in vocab] for variants in GROUPS.values()]
    used = [i for group in groups for i in group]
    if len(used) != len(set(used)):
        raise ValueError("Grupos XEUS superpuestos")
    groups.append(sorted(set(range(logits.shape[1])) - set(used)))
    return np.stack([logsumexp(logp[:, group], axis=1) if group else
                     np.full(len(logp), -np.inf) for group in groups], axis=1)


def score_xeus(logits, vocab, expected, duration):
    logp = atomic_log_probs(logits, vocab)
    targets, spans = [], []
    for phone in expected:
        start = len(targets)
        targets.extend(LABELS.index(p) for p in DIPHTHONGS.get(phone, [phone]))
        spans.append((start, len(targets)))
    path = forced_align(logp, targets)
    observed, insertions, distance = edit_alignment(targets, greedy_decode(logp))
    units = []
    for phone, (first, end) in zip(expected, spans, strict=True):
        indices = np.arange(first, end)
        frames = np.flatnonzero(np.isin(path, 2 * indices + 1))
        frame_targets = np.array(targets)[(path[frames] - 1) // 2]
        expected_logp = logp[frames, frame_targets]
        observed_atoms = observed[first:end]
        units.append({"expected": phone,
            "observed": " ".join(LABELS[p] if p else "SIL" for p in observed_atoms),
            "diagnostic_available": False,
            "score": float(np.mean(np.max(logp[frames, 1:], axis=1) - expected_logp)),
            "posterior_score": float(-np.mean(expected_logp)),
            "free_disagreement": observed_atoms != targets[first:end],
            "start_ms": round(frames[0] * duration / len(logp) * 1000),
            "end_ms": round((frames[-1] + 1) * duration / len(logp) * 1000)})
    # Distancia atómica: no equiparar con PER por fonema ARPAbet de otros modelos.
    return units, insertions, distance, len(targets)
