"""CTC prefix beam sin texto, léxico ni modelo de lenguaje; uso experimental."""

import numpy as np
from scipy.special import logsumexp


def prefix_beam(logits, blank_id=0, width=8, frame_topk=20):
    """Suma rutas por prefijo. La poda hace aproximado el resultado con vocabularios grandes."""
    logp = np.asarray(logits) - logsumexp(logits, axis=1, keepdims=True)
    beam = {(): (0., -np.inf)}  # termina en blank / etiqueta
    for frame in logp:
        labels = set(np.argsort(frame)[-frame_topk:].tolist()) | {blank_id}
        candidates = {}

        def add(prefix, blank=-np.inf, label=-np.inf):
            old_blank, old_label = candidates.get(prefix, (-np.inf, -np.inf))
            candidates[prefix] = (np.logaddexp(old_blank, blank), np.logaddexp(old_label, label))

        for prefix, (pb, pn) in beam.items():
            total = np.logaddexp(pb, pn)
            add(prefix, blank=total + frame[blank_id])
            for c in labels - {blank_id}:
                if prefix and c == prefix[-1]:
                    add(prefix, label=pn + frame[c])
                    add(prefix + (c,), label=pb + frame[c])
                else:
                    add(prefix + (c,), label=total + frame[c])
        beam = dict(sorted(candidates.items(), key=lambda row: (-np.logaddexp(*row[1]), row[0]))[:width])
    return [(prefix, float(np.logaddexp(*scores))) for prefix, scores in
            sorted(beam.items(), key=lambda row: (-np.logaddexp(*row[1]), row[0]))]
