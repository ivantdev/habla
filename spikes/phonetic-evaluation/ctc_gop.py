"""GOP-CTC-AF-SD: marginaliza alineaciones y permite sustitución o borrado del objetivo.

Basado en Cao et al., Interspeech 2024, §3.2/3.3:
https://www.isca-archive.org/interspeech_2024/cao24b_interspeech.pdf
No implementa la variante SDI de inserciones arbitrarias ni entrena un clasificador.
"""

import numpy as np
import torch
from torch.nn.functional import ctc_loss


def alignment_free_gop(logp, targets, device="cpu"):
    """Score = log(sum P(referencias SD)) - log P(referencia canónica).

    Enumera exactamente un reemplazo (incluido el sonido original) o un borrado
    por unidad. CTC suma todas las alineaciones para cada secuencia. Las secuencias
    en el denominador son distintas para una posición dada; no se duplica masa.
    El score positivo NO es una probabilidad calibrada de error.
    """
    if not targets or 0 in targets:
        raise ValueError("Se requiere referencia no vacía sin blank")
    sequences = [list(targets)]
    spans = []
    for i in range(len(targets)):
        start = len(sequences)
        for phone in range(1, logp.shape[1]):
            sequences.append([*targets[:i], phone, *targets[i + 1:]])
        sequences.append([*targets[:i], *targets[i + 1:]])
        spans.append((start, len(sequences)))
    # Evita replicar logits para toda la frase a la vez: lotes acotados de variantes.
    likelihoods = []
    base = torch.as_tensor(np.asarray(logp), dtype=torch.float32, device=device)
    with torch.inference_mode():
        for offset in range(0, len(sequences), 128):
            batch = sequences[offset:offset + 128]
            lengths = torch.tensor([len(s) for s in batch], dtype=torch.long)
            flat = torch.tensor([p for s in batch for p in s], dtype=torch.long)
            expanded = base[:, None, :].expand(-1, len(batch), -1).contiguous()
            losses = ctc_loss(expanded, flat, torch.full((len(batch),), len(logp), dtype=torch.long),
                              lengths, blank=0, reduction="none", zero_infinity=False)
            likelihoods.append(-losses.cpu())
    ll = torch.cat(likelihoods)
    canonical = ll[0]
    if not torch.isfinite(canonical):
        raise ValueError("Referencia canónica CTC imposible")
    scores, hypotheses = [], []
    for start, end in spans:
        scores.append(float(torch.logsumexp(ll[start:end], dim=0) - canonical))
        best = int(ll[start:end].argmax())
        hypotheses.append(best + 1 if best < logp.shape[1] - 1 else 0)
    return scores, hypotheses
