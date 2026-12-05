"""CTC/GOP experimental. Los tiempos humanos solo se usan para auditar, no para puntuar."""

import re

import numpy as np
from scipy.special import logsumexp


# Correspondencias de inventario, fijadas antes de medir. No son una guía RNF-06.
# AH incluye schwa porque el corpus mezcla AH0/AH1; no se evalúa acento léxico.
PHONE_IPA = {
    "AA": ["ɑː", "ɑ", "ɒ"], "AE": ["æ"], "AH": ["ʌ", "ə", "ɐ", "ᵻ"],
    "AO": ["ɔː", "ɔ"], "AW": ["aʊ"], "AY": ["aɪ"], "B": ["b"],
    "CH": ["tʃ"], "D": ["d"], "DH": ["ð"], "EH": ["ɛ"],
    "ER": ["ɚ", "ɜː", "ɜ"], "EY": ["eɪ"], "F": ["f"], "G": ["ɡ"],
    "HH": ["h"], "IH": ["ɪ"], "IY": ["iː", "i"], "JH": ["dʒ"],
    "K": ["k"], "L": ["l", "ɫ", "l̩"], "M": ["m"], "N": ["n", "n̩"],
    "NG": ["ŋ"], "OW": ["oʊ"], "OY": ["ɔɪ", "oɪ"], "P": ["p"],
    "R": ["ɹ", "r", "ɻ"], "S": ["s"], "SH": ["ʃ"], "T": ["t", "ɾ"],
    "TH": ["θ"], "UH": ["ʊ"], "UW": ["uː", "u"], "V": ["v"],
    "W": ["w"], "Y": ["j"], "Z": ["z"], "ZH": ["ʒ"],
}
PHONES = ["<blank>", *PHONE_IPA, "<other>"]
SILENCE = {"", "SIL", "SP", "SPN", "PAU"}


def normalize_phone(label):
    # Dos erratas del original: ABA/a0025 «ER)» y ERMS/a0097 «Y_».
    phone = re.sub(r"[012*]", "", label.strip().rstrip("_)")).upper()
    return "AH" if phone == "AX" else phone


def parse_annotation(label):
    parts = [p.strip() for p in label.split(",")]
    expected = normalize_phone(parts[0])
    if len(parts) == 1:
        return {"expected": expected, "observed": expected, "kind": "correct"}
    if len(parts) != 3 or parts[2].lower() not in {"s", "d", "a"}:
        raise ValueError(f"Etiqueta no reconocida: {label!r}")
    return {"expected": expected, "observed": normalize_phone(parts[1]),
            "kind": {"s": "substitution", "d": "deletion", "a": "insertion"}[parts[2].lower()]}


def group_log_probs(logits, vocab, inventory="ipa"):
    """Suma probabilidades por inventario; conserva residual y blank en el denominador."""
    logp = logits - logsumexp(logits, axis=1, keepdims=True)
    # HuPER emite «|» entre palabras. Es un separador, no un sonido desconocido.
    # Se marginaliza junto con blank; BOS/EOS tampoco son fonemas observados.
    separators = ["<pad>", "<s>", "</s>"] if inventory == "ipa" else ["<PAD>", "<BOS>", "<EOS>", "<s>", "</s>", "|"]
    ids = [[vocab[p] for p in separators if p in vocab and vocab[p] < logits.shape[1]]]
    for phone, variants in PHONE_IPA.items():
        if inventory == "arpabet":
            variants = [phone, "DX"] if phone == "T" else [phone]
        ids.append([vocab[p] for p in variants if p in vocab])
    used = [i for group in ids for i in group]
    if len(used) != len(set(used)):
        raise ValueError("El mapeo de grupos debe ser disjunto")
    ids.append(sorted(set(range(logits.shape[1])) - set(used)))
    return np.stack([logsumexp(logp[:, group], axis=1) if group else
                     np.full(len(logp), -np.inf) for group in ids], axis=1)


def forced_align(logp, targets, blank=0):
    """Viterbi CTC: incluye blank, prohíbe saltar entre etiquetas consecutivas iguales."""
    if not targets or blank in targets:
        raise ValueError("Se requiere una secuencia no vacía sin blank")
    labels = np.full(2 * len(targets) + 1, blank, dtype=int)
    labels[1::2] = targets
    skip_allowed = np.zeros(len(labels), dtype=bool)
    skip_allowed[2:] = (labels[2:] != blank) & (labels[2:] != labels[:-2])
    previous = np.full(len(labels), -np.inf)
    previous[:2] = logp[0, labels[:2]]
    back = np.zeros((len(logp), len(labels)), dtype=np.int8)
    for t in range(1, len(logp)):
        advance = np.r_[-np.inf, previous[:-1]]
        skip = np.r_[-np.inf, -np.inf, previous[:-2]]
        skip[~skip_allowed] = -np.inf
        choices = np.stack([previous, advance, skip])
        back[t] = choices.argmax(axis=0)
        previous = choices.max(axis=0) + logp[t, labels]
    state = len(labels) - 2 + int(previous[-1] > previous[-2])
    if not np.isfinite(previous[state]):
        raise ValueError("No existe alineación CTC para esta duración/secuencia")
    path = np.empty(len(logp), dtype=int)
    for t in range(len(logp) - 1, -1, -1):
        path[t] = state
        state -= int(back[t, state])
    return path


def greedy_decode(logp):
    frames = logp.argmax(axis=1)
    return [int(p) for i, p in enumerate(frames) if p and (i == 0 or p != frames[i - 1])]


def edit_alignment(expected, observed, return_positions=False):
    """Levenshtein determinista; devuelve hipótesis por fonema e inserciones separadas."""
    costs = np.zeros((len(expected) + 1, len(observed) + 1), dtype=int)
    costs[:, 0] = np.arange(len(expected) + 1)
    costs[0] = np.arange(len(observed) + 1)
    for i, a in enumerate(expected, 1):
        for j, b in enumerate(observed, 1):
            costs[i, j] = min(costs[i - 1, j - 1] + (a != b),
                              costs[i - 1, j] + 1, costs[i, j - 1] + 1)
    aligned = [None] * len(expected)
    positions = [None] * len(expected)
    insertions = []
    i, j = len(expected), len(observed)
    while i or j:
        if i and j and costs[i, j] == costs[i - 1, j - 1] + (expected[i - 1] != observed[j - 1]):
            aligned[i - 1] = observed[j - 1]
            positions[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif i and costs[i, j] == costs[i - 1, j] + 1:
            i -= 1
        else:
            insertions.append({"after_unit": i - 1, "observed": observed[j - 1]})
            j -= 1
    result = (aligned, list(reversed(insertions)), int(costs[-1, -1]))
    return (*result, positions) if return_positions else result


def score_phones(logp, expected, duration, target_alias=None):
    target_alias = target_alias or {}
    targets = [PHONES.index(target_alias.get(p, p)) for p in expected]
    path = forced_align(logp, targets)
    aligned, insertions, distance = edit_alignment(targets, greedy_decode(logp))
    units = []
    for i, target in enumerate(targets):
        frames = np.flatnonzero(path == 2 * i + 1)
        # Posterior ratio vs best nonblank phone, on forced nonblank states only.
        # Un score mayor indica más evidencia contra el fonema esperado; no es probabilidad.
        gop = np.mean(logp[frames, target] - np.max(logp[frames, 1:], axis=1))
        observed = aligned[i]
        units.append({"expected": expected[i], "observed": PHONES[observed] if observed else "SIL",
                      "score": float(-gop),
                      "posterior_score": float(-np.mean(logp[frames, target])),
                      "free_disagreement": observed != target,
                      "start_ms": round(frames[0] * duration / len(logp) * 1000),
                      "end_ms": round((frames[-1] + 1) * duration / len(logp) * 1000)})
    return units, insertions, distance
