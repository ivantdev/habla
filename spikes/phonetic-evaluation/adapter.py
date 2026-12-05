"""Normaliza resultados del spike a C-05; no accede al almacenamiento de otros módulos.

Solo para integración con fixtures hasta cerrar S01-P-01/S08-P-01. La guía y las
anclas reales siguen siendo entregables de B/C. No decide validez del audio.
"""

import math
import uuid

from phonetics import PHONE_IPA


def to_phonetic_result(*, units, profile, practice_id, source_audio_id, anchor_phrase_id,
                       anchor_set_version, evaluator_version, calibration_version,
                       approved_units):
    """approved_units: IDs del ancla revisados con la guía; vacío emite cero errores.

    La confianza conserva la escala GOP (nats), no un porcentaje. No se publica
    un fonema observado: el diagnóstico libre aún no tiene precisión suficiente.
    El llamador debe garantizar autorización, validez, estado y publicación (C-09).
    """
    if profile["method"] != "posterior_score":
        raise ValueError("Este adaptador requiere GOP posterior y umbrales compatibles")
    if not all([practice_id, source_audio_id, anchor_phrase_id, anchor_set_version,
                evaluator_version, calibration_version]):
        raise ValueError("IDs y versiones son obligatorios")
    namespace = uuid.uuid5(uuid.NAMESPACE_URL,
        f"habla:{practice_id}:{source_audio_id}:{anchor_phrase_id}:{anchor_set_version}:{evaluator_version}:{calibration_version}")
    result = {"id": str(namespace), "practice_id": practice_id, "source_audio_id": source_audio_id,
              "source_kind": "anchor", "anchor_phrase_id": anchor_phrase_id,
              "evaluator_version": evaluator_version, "calibration_version": calibration_version,
              "anchor_set_version": anchor_set_version, "coverage": [], "evidence": []}
    seen = set()
    for row in units:
        unit_id = f"{anchor_phrase_id}:phone:{row['unit']}"
        if unit_id in seen:
            raise ValueError("Unidad duplicada")
        seen.add(unit_id)
        start, end = row["start_ms"], row["end_ms"]
        if not (0 <= start < end):
            raise ValueError("Intervalo acústico inválido")
        phone = row["expected"]
        expected = PHONE_IPA[phone][0]
        score = row["posterior_score"]
        threshold = profile["thresholds"].get(phone)
        usable = math.isfinite(score) and threshold is not None
        coverage = {"unit_id": unit_id, "start_ms": start, "end_ms": end,
                    "expected_sound": expected, "status": "evaluated" if usable else "not_evaluated"}
        if not usable:
            coverage["reason"] = "sound_not_calibrated" if threshold is None else "invalid_acoustic_score"
        result["coverage"].append(coverage)
        if usable and score >= threshold and unit_id in approved_units:
            result["evidence"].append({"id": str(uuid.uuid5(namespace, unit_id)), "unit_id": unit_id,
                "start_ms": start, "end_ms": end, "expected_sound": expected,
                "error_type": "phonetic_difference", "confidence": score,
                "decision_threshold": threshold, "method": "ctc-gop-posterior-nats"})
    return result
