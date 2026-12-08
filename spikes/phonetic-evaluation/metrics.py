"""Métricas SPEC-01/METRICS: precisión indefinida sin detecciones, bootstrap por hablante."""

import numpy as np


def counts(rows, threshold, gated=False):
    result = dict(TR=0, FR=0, FA=0, TA=0)
    diagnostic_correct = diagnostic_available = 0
    for row in rows:
        predicted = row["score"] >= threshold and (not gated or row["free_disagreement"])
        error = row["kind"] != "correct"
        result[("TR" if error else "FR") if predicted else ("FA" if error else "TA")] += 1
        if error and predicted and row.get("diagnostic_available", True) and row["reference_observed"] not in {"ERR", "<other>"}:
            diagnostic_available += 1
            diagnostic_correct += row["observed"] == row["reference_observed"]
    tr, fr, fa = result["TR"], result["FR"], result["FA"]
    p = tr / (tr + fr) if tr + fr else None
    r = tr / (tr + fa) if tr + fa else None
    return {**result, "precision": p, "recall": r,
            "f1": 2 * tr / (2 * tr + fr + fa) if 2 * tr + fr + fa else None,
            "diagnostic_precision": diagnostic_correct / diagnostic_available if diagnostic_available else None,
            "diagnostic_correct": diagnostic_correct, "diagnostic_denominator": diagnostic_available,
            "goal_met": p is not None and p >= 0.70}


def select_threshold(rows, gated=False, target_precision=0.70):
    scores = np.array([r["score"] for r in rows], dtype=float)
    eligible = np.array([not gated or r["free_disagreement"] for r in rows])
    truth = np.array([r["kind"] != "correct" for r in rows])
    # Evaluar todos los umbrales únicos sin bucle cuadrático sobre los fonemas.
    order = np.argsort(-scores[eligible], kind="stable")
    values, errors = scores[eligible][order], truth[eligible][order]
    if not len(values):
        raise ValueError("No hay unidades elegibles")
    last_tie = np.r_[values[:-1] != values[1:], True]
    tr = errors.cumsum()[last_tie]
    detections = np.arange(1, len(values) + 1)[last_tie]
    precision = tr / detections
    recall = tr / truth.sum() if truth.sum() else np.zeros_like(precision)
    thresholds = values[last_tie]
    feasible = np.flatnonzero(precision >= target_precision)
    if len(feasible):
        best = max(feasible, key=lambda i: (recall[i], precision[i], thresholds[i]))
    else:
        best = max(range(len(precision)), key=lambda i: (precision[i], recall[i], thresholds[i]))
    curve = [{"threshold": float(t), "precision": float(p), "recall": float(r),
              "detections": int(n)} for t, p, r, n in zip(thresholds, precision, recall, detections)]
    threshold = float(thresholds[best])
    return threshold, counts(rows, threshold, gated), curve


def speaker_bootstrap(rows, threshold, gated=False, repeats=2000, seed=20261205):
    speakers = sorted({r["speaker"] for r in rows})
    per_speaker = [counts([r for r in rows if r["speaker"] == s], threshold, gated) for s in speakers]
    matrix = np.array([[r[k] for k in ("TR", "FR", "FA", "TA")] for r in per_speaker])
    rng = np.random.default_rng(seed)
    totals = matrix[rng.integers(0, len(speakers), (repeats, len(speakers)))].sum(axis=1)
    tr, fr, fa, _ = totals.T
    intervals = {}
    for name, denominator in [("precision", tr + fr), ("recall", tr + fa)]:
        valid = denominator > 0
        values = tr[valid] / denominator[valid]
        intervals[name] = {"low": float(np.quantile(values, .025)) if len(values) else None,
                           "high": float(np.quantile(values, .975)) if len(values) else None,
                           "undefined_replicates": int((~valid).sum())}
    return {"unit": "speaker", "speakers": speakers, "repeats": repeats, "seed": seed,
            "threshold_refitted_in_bootstrap": False, "intervals": intervals}


def summarize(rows):
    results = {}
    variants = [("gop", False, rows), ("gop_with_free_disagreement", True, rows)]
    if all("posterior_score" in r for r in rows):
        posterior_rows = [{**r, "score": r["posterior_score"]} for r in rows]
        variants.extend([("gop_posterior", False, posterior_rows),
                         ("gop_posterior_with_free_disagreement", True, posterior_rows)])
    for name, gated, scored_rows in variants:
        threshold, metrics, curve = select_threshold(scored_rows, gated)
        results[name] = {"threshold": threshold, "metrics": metrics,
                         "bootstrap_95": speaker_bootstrap(scored_rows, threshold, gated),
                         "by_l1": {l1: counts([r for r in scored_rows if r["l1"] == l1], threshold, gated)
                                   for l1 in sorted({r["l1"] for r in rows})},
                         "error_recall": {kind: counts([r for r in scored_rows if r["kind"] == kind], threshold, gated)
                                          for kind in ["substitution", "deletion"]},
                         "curve": curve}
    return results
