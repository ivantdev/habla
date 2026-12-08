"""Comité GOP conservador: contrasta la misma oportunidad, sin etiquetas humanas.

No autoriza audio ni publica observaciones. Las hipótesis agrupadas solo sirven
para corroborar una diferencia: no se exportan como diagnóstico del sonido real.
"""

import math

from phonetics import PHONE_IPA
from xeus import DIPHTHONGS


POLICIES = ("base", "xeus", "base_p80", "base_corroborated", "both_calibrated", "agreement_calibrated")
ATOMS = {**DIPHTHONGS, "CH": ["T", "SH"], "JH": ["D", "ZH"]}
KNOWN = set(PHONE_IPA) | {"A", "E", "O", "SIL"}


def hypothesis(value):
    parts = value.split()
    if not parts or any(p not in KNOWN for p in parts):
        return None
    return tuple(a for p in parts for a in ATOMS.get(p, [p]))


def interval_gap(a, b):
    return max(0, a["start_ms"] - b["end_ms"], b["start_ms"] - a["end_ms"])


def classify(a, b, thresholds, policy, max_gap_ms=80):
    """Devuelve evaluated/not_evaluated + candidate; no devuelve «pronunciación correcta»."""
    if policy not in POLICIES:
        raise ValueError("Política desconocida")
    if a["unit"] != b["unit"] or a["expected"] != b["expected"]:
        raise ValueError("Las oportunidades deben corresponder a la misma referencia")
    required = (a,) if policy in {"base", "base_p80"} else (b,) if policy == "xeus" else (a, b)
    for row in required:
        if not (0 <= row["start_ms"] < row["end_ms"]) or not math.isfinite(row["posterior_score"]):
            return {"status": "not_evaluated", "candidate": False, "reason": "invalid_acoustic_evidence"}
    threshold_key = policy if policy in {"base_p80", "agreement_calibrated"} else "w2v2-base"
    ta = thresholds[threshold_key].get(a["expected"])
    tb = thresholds["xeus"].get(b["expected"])
    if policy in {"base", "base_p80", "xeus"}:
        row, threshold = (b, tb) if policy == "xeus" else (a, ta)
        if threshold is None:
            return {"status": "not_evaluated", "candidate": False, "reason": "sound_not_calibrated"}
        return {"status": "evaluated", "candidate": row["posterior_score"] >= threshold,
                "reason": "single_model_threshold"}
    if ta is None or (policy == "both_calibrated" and tb is None):
        return {"status": "not_evaluated", "candidate": False, "reason": "sound_not_calibrated"}
    ha, hb = hypothesis(a["observed"]), hypothesis(b["observed"])
    if ha is None or hb is None:
        return {"status": "not_evaluated", "candidate": False, "reason": "unmapped_hypothesis"}
    if interval_gap(a, b) > max_gap_ms:
        return {"status": "not_evaluated", "candidate": False, "reason": "interval_disagreement"}
    if ha != hb or a["free_disagreement"] != b["free_disagreement"]:
        return {"status": "not_evaluated", "candidate": False, "reason": "recognizer_disagreement"}
    if not a["free_disagreement"]:
        return {"status": "evaluated", "candidate": False, "reason": "no_free_difference"}
    candidate = a["posterior_score"] >= ta and (policy != "both_calibrated" or b["posterior_score"] >= tb)
    return {"status": "evaluated", "candidate": candidate,
            "reason": "corroborated_difference" if candidate else "below_threshold"}


def fuse(base_result, xeus_result, profile):
    """Salida experimental trazable para un audio; no es un PhoneticResult autorizado."""
    if base_result["model_key"] != "w2v2-base" or xeus_result["model_key"] != "xeus":
        raise ValueError("Se requieren exactamente base y XEUS")
    a_hash, b_hash = base_result.get("audio_sha256_pcm16k"), xeus_result.get("audio_sha256_pcm16k")
    if not a_hash or a_hash != b_hash:
        raise ValueError("Los modelos deben haber recibido el mismo PCM")
    for result in (base_result, xeus_result):
        key = result["model_key"]
        if result["revision"] != profile["models"][key]["revision"]:
            raise ValueError("Revisión incompatible con calibración")
    if base_result["reference"]["phones"] != xeus_result["reference"]["phones"]:
        raise ValueError("Referencias distintas")
    base_units, xeus_units = base_result["units"], xeus_result["units"]
    if not base_units or len(base_units) != len(xeus_units) or len(base_units) != len(base_result["reference"]["phones"]):
        raise ValueError("Cobertura desigual entre modelos")
    output = []
    seen = set()
    for i, (a, b) in enumerate(zip(base_units, xeus_units, strict=True)):
        if a["unit"] in seen:
            raise ValueError("Oportunidad duplicada")
        seen.add(a["unit"])
        if a["unit"] != i or a["expected"] != base_result["reference"]["phones"][i]:
            raise ValueError("Las oportunidades deben conservar la referencia completa y su orden")
        decision = classify(a, b, profile["thresholds"], profile["policy"], profile["interval_max_gap_ms"])
        output.append({"unit": a["unit"], "expected": a["expected"], **decision,
                       "start_ms": min(a["start_ms"], b["start_ms"]),
                       "end_ms": max(a["end_ms"], b["end_ms"]),
                       "diagnostic_available": False,
                       "model_evidence": {key: {**{field: row[field] for field in
                           ("posterior_score", "free_disagreement", "start_ms", "end_ms")},
                           "grouped_hypothesis": row["observed"],
                           "threshold": profile["thresholds"]["agreement_calibrated" if key == "w2v2-base" and profile["policy"] == "agreement_calibrated" else key].get(row["expected"])}
                           for key, row in [("w2v2-base", a), ("xeus", b)]}})
    return {"policy": profile["policy"], "calibration_version": profile["calibration_version"],
            "audio_sha256_pcm16k": a_hash,
            "models": profile["models"], "method": profile["method"], "protocol_sha256": profile["protocol_sha256"],
            "opportunities": len(output), "evaluated_opportunities": sum(r["status"] == "evaluated" for r in output),
            "candidate_count": sum(r["candidate"] for r in output), "units": output,
            "status": "experimental_candidates_require_pedagogical_review"}
