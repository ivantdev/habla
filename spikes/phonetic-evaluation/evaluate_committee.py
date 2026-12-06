"""Compara comité y motores individuales sobre validación, con calibración por fold.

Reutiliza scores GOP fijados y verifica pares, audio y anotaciones. No recibe
etiquetas humanas en el clasificador ni usa la partición de prueba.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import numpy as np

from calibrate import fit
from committee import POLICIES, classify
from evaluate import MODELS
from metrics import counts, speaker_bootstrap
from smoke import sha256


HERE = Path(__file__).resolve().parent


def load_pairs(inputs, dataset_protocol):
    loaded, sources, utterances = {}, {}, {}
    for key, path in inputs.items():
        report = json.loads((path / "report.json").read_text())
        if report["model"]["revision"] != MODELS[key]["revision"]:
            raise ValueError("Modelo incompatible")
        if report["protocol_sha256"] != sha256(dataset_protocol):
            raise ValueError("Partición incompatible")
        if report["failures"]:
            raise ValueError("Resolver fallos antes de comparar coberturas")
        loaded[key], per_uid = {}, {}
        for line in (path / "units.jsonl").read_text().splitlines():
            row = json.loads(line)
            uid = (row["uid"], row["unit"])
            if uid in loaded[key]:
                raise ValueError("Unidad duplicada")
            loaded[key][uid] = row
            per_uid.setdefault(row["uid"], set()).add(row["unit"])
        utterances[key] = {u["uid"]: u for u in json.loads((path / "utterances.json").read_text())}
        if len(loaded[key]) != report["units"] or len(utterances[key]) != report["utterances"]:
            raise ValueError("El reporte no corresponde a sus oportunidades")
        if set(per_uid) != set(utterances[key]):
            raise ValueError("Falta cobertura de enunciados")
        for uid, utterance in utterances[key].items():
            if per_uid[uid] != set(range(utterance["expected_phones"])):
                raise ValueError("Faltan oportunidades en la referencia")
        sources[key] = {"path": str(path), "hashes": {n: sha256(path / n) for n in
                        ("report.json", "units.jsonl", "utterances.json")},
                        "dataset_manifest_sha256": report["dataset_manifest_sha256"]}
    base, xeus = loaded["w2v2-base"], loaded["xeus"]
    if sources["w2v2-base"]["dataset_manifest_sha256"] != sources["xeus"]["dataset_manifest_sha256"]:
        raise ValueError("Manifiestos de datos distintos")
    if base.keys() != xeus.keys() or utterances["w2v2-base"].keys() != utterances["xeus"].keys():
        raise ValueError("Deben conservarse todas las oportunidades en ambos modelos")
    for uid, a in utterances["w2v2-base"].items():
        b = utterances["xeus"][uid]
        for field in ("audio_sha256", "annotation_sha256", "duration", "expected_phones"):
            if a[field] != b[field]:
                raise ValueError(f"Entrada distinta: {uid}/{field}")
    pairs = [(base[k], xeus[k]) for k in sorted(base)]
    validation = set(json.loads(dataset_protocol.read_text())["speakers"]["validation"])
    for a, b in pairs:
        for field in ("uid", "unit", "speaker", "l1", "expected", "kind", "reference_observed", "original_label"):
            if a[field] != b[field]:
                raise ValueError(f"Oportunidad incompatible: {a['uid']}/{a['unit']}/{field}")
        if a["speaker"] not in validation:
            raise ValueError("Solo validación autorizada en este experimento")
    return pairs, sources, len(utterances["w2v2-base"])


def calibrate(pairs, protocol):
    thresholds, support = {}, {}
    for index, key in enumerate(("w2v2-base", "xeus")):
        rows = [{**pair[index], "score": pair[index]["posterior_score"]} for pair in pairs]
        thresholds[key], support[key] = fit(rows, target_precision=protocol["target_precision"],
            min_detections=protocol["min_detections"], min_speakers=protocol["min_detection_speakers"])
    if "base_p80" in protocol["policies"]:
        rows = [{**a, "score": a["posterior_score"]} for a, _ in pairs]
        thresholds["base_p80"], support["base_p80"] = fit(rows, target_precision=.80,
            min_detections=protocol["min_detections"], min_speakers=protocol["min_detection_speakers"])
    if "agreement_calibrated" in protocol["policies"]:
        # Elegibilidad sin etiquetas: exactamente la misma regla acústica que en inferencia.
        gate_thresholds = {"w2v2-base": {a["expected"]: -float("inf") for a, _ in pairs}, "xeus": {}}
        rows = [{**a, "score": a["posterior_score"]} for a, b in pairs
                if classify(a, b, gate_thresholds, "base_corroborated", protocol["interval_max_gap_ms"])["candidate"]]
        thresholds["agreement_calibrated"], support["agreement_calibrated"] = fit(rows,
            target_precision=protocol["target_precision"], min_detections=protocol["min_detections"],
            min_speakers=protocol["min_detection_speakers"])
    return thresholds, support


def predict(pairs, thresholds, policy, protocol):
    output = []
    for a, b in pairs:
        # El clasificador usa solo el subconjunto acústico; no recibe etiquetas/tiempos humanos.
        fields = ("unit", "expected", "observed", "posterior_score", "free_disagreement", "start_ms", "end_ms")
        aa, bb = ({k: r[k] for k in fields} for r in (a, b))
        decision = classify(aa, bb, thresholds, policy, protocol["interval_max_gap_ms"])
        output.append({"uid": a["uid"], "unit": a["unit"], "speaker": a["speaker"], "l1": a["l1"],
                       "expected": a["expected"], "kind": a["kind"], **decision,
                       "score": 1. if decision["candidate"] else -1., "diagnostic_available": False})
    return output


def summary(rows, bootstrap=False):
    result = {"detection": counts(rows, 0.), "opportunities": len(rows),
              "evaluated_opportunities": sum(r["status"] == "evaluated" for r in rows),
              "not_evaluated_opportunities": sum(r["status"] == "not_evaluated" for r in rows),
              "abstention_reasons": dict(Counter(r["reason"] for r in rows if r["status"] == "not_evaluated")),
              "errors_not_evaluated": sum(r["status"] == "not_evaluated" and r["kind"] != "correct" for r in rows),
              "evaluated_no_candidate": sum(r["status"] == "evaluated" and not r["candidate"] for r in rows)}
    result["coverage"] = result["evaluated_opportunities"] / len(rows) if rows else None
    if bootstrap:
        result["bootstrap_95"] = speaker_bootstrap(rows, 0.)
    return result


def error_recall(rows):
    # Un subconjunto compuesto solo por errores no permite estimar precisión.
    detected = sum(r["candidate"] for r in rows)
    return {"annotated_errors": len(rows), "detected_errors": detected,
            "recall": detected / len(rows) if rows else None,
            "not_evaluated_errors": sum(r["status"] == "not_evaluated" for r in rows)}


def paired_differences(single, committee):
    speakers = sorted({r["speaker"] for r in single})
    matrix = []
    for s in speakers:
        matrix.append([[counts([r for r in rows if r["speaker"] == s], 0.)[k]
                        for k in ("TR", "FR", "FA", "TA")] for rows in (single, committee)])
    rng = np.random.default_rng(20261205)
    totals = np.array(matrix)[rng.integers(0, len(speakers), (2000, len(speakers)))].sum(axis=1)
    def values(index):
        tr, fr, fa, _ = totals[:, index, :].T
        return tr, fr, fa
    a, b = values(0), values(1)
    valid = ((a[0] + a[1]) > 0) & ((b[0] + b[1]) > 0)
    precision = b[0][valid] / (b[0] + b[1])[valid] - a[0][valid] / (a[0] + a[1])[valid]
    recall = b[0] / (b[0] + b[2]) - a[0] / (a[0] + a[2])
    return {"unit": "speaker", "repeats": 2000, "seed": 20261205, "direction": "committee minus named single comparator",
            "precision_delta_95": [float(np.quantile(precision, q)) for q in (.025, .975)] if len(precision) else None,
            "recall_delta_95": [float(np.quantile(recall, q)) for q in (.025, .975)],
            "FR_delta_95": [float(np.quantile(b[1] - a[1], q)) for q in (.025, .975)],
            "undefined_precision_replicates": int((~valid).sum()), "threshold_refitted_in_bootstrap": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/apr/runs/gop-validation-v2"))
    parser.add_argument("--xeus", type=Path, default=Path("data/apr/runs/xeus-validation-v1"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, default=HERE / "committee_protocol_v2.json")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    protocol_path = args.protocol
    protocol = json.loads(protocol_path.read_text())
    policies = protocol["policies"]
    if any(p not in POLICIES for p in policies):
        parser.error("Política desconocida en protocolo")
    pairs, sources, utterances = load_pairs({"w2v2-base": args.base, "xeus": args.xeus}, HERE / "protocol.json")
    thresholds, support = calibrate(pairs, protocol)
    in_sample = {policy: predict(pairs, thresholds, policy, protocol) for policy in policies}
    held_out = {policy: [] for policy in policies}
    folds = {}
    for speaker in sorted({a["speaker"] for a, _ in pairs}):
        train = [p for p in pairs if p[0]["speaker"] != speaker]
        validation = [p for p in pairs if p[0]["speaker"] == speaker]
        fitted, _ = calibrate(train, protocol)
        folds[speaker] = {"thresholds": fitted, "training_speakers": sorted({a["speaker"] for a, _ in train}),
                          "metrics": {}}
        for policy in policies:
            predictions = predict(validation, fitted, policy, protocol)
            held_out[policy].extend(predictions)
            folds[speaker]["metrics"][policy] = summary(predictions)
        print(f"Hablante excluido {speaker}: predicción con umbrales de otras cinco voces", flush=True)
    report = {"purpose": "committee_exploratory_validation_not_final_test_or_pedagogical_accuracy",
              "date": datetime.now(timezone.utc).isoformat(), "command": [sys.executable, *sys.argv],
              "protocol": protocol, "protocol_sha256": sha256(protocol_path), "sources": sources,
              "source_hashes": {p.name: sha256(p) for p in HERE.glob("*.py")},
              "utterances": utterances, "opportunities": len(pairs), "support": support,
              "in_sample": {p: summary(r, bootstrap=True) for p, r in in_sample.items()},
              "held_out_validation_speakers": {p: summary(r, bootstrap=True) for p, r in held_out.items()},
              "paired_held_out_differences": {f"{p}_vs_{baseline}": paired_differences(held_out[baseline], held_out[p])
                                             for baseline in policies if baseline in {"base", "base_p80"}
                                             for p in policies if p not in {"base", "base_p80", "xeus"}},
              "folds": folds,
              "held_out_by_l1": {p: {l1: summary([r for r in rows if r["l1"] == l1])
                                      for l1 in sorted({r["l1"] for r in rows})} for p, rows in held_out.items()},
              "held_out_by_phone": {p: {phone: summary([r for r in rows if r["expected"] == phone])
                                        for phone in sorted({r["expected"] for r in rows})} for p, rows in held_out.items()},
              "held_out_by_error_type": {p: {kind: error_recall([r for r in rows if r["kind"] == kind])
                                             for kind in ("substitution", "deletion")} for p, rows in held_out.items()},
              "limitations": ["Canonical references; transfer to eSpeak/user anchors not validated by these labels.",
                              "Corpus labels are phonetic deviations, not reviewed RNF-06 pedagogical errors.",
                              "One speaker per L1; only six validation speakers; exploratory after previous analyses.",
                              "Grouped GOP hypotheses have inventory/alignment limits; no diagnostic accuracy claimed.",
                              "Insertions separate; no invented expected-phone denominator for them.",
                              "Binary confusion counts retain abstentions as non-detections; they are not evaluated-correct in coverage.",
                              "No test speakers, SpeechOcean, new training or external provider used."]}
    if "base_p80" in held_out:
        # Desglose descriptivo posterior: no se usa para ajustar ni elegir un umbral nuevo.
        corroborated = {(r["uid"], r["unit"]): r["candidate"] for r in held_out["base_corroborated"]}
        report["base_p80_detection_strata_posthoc"] = {}
        for agrees in (True, False):
            rows = [r for r in held_out["base_p80"] if r["candidate"] and corroborated[r["uid"], r["unit"]] == agrees]
            tr = sum(r["kind"] != "correct" for r in rows)
            report["base_p80_detection_strata_posthoc"][str(agrees)] = {
                "corroborated": agrees, "detections": len(rows), "TR": tr, "FR": len(rows) - tr,
                "precision": tr / len(rows) if rows else None}
    args.output.mkdir(parents=True)
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    for policy in policies:
        with (args.output / f"{policy}-held-out.jsonl").open("w") as stream:
            for row in held_out[policy]:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    for policy in (p for p in policies if p not in {"base", "base_p80", "xeus"}):
        profile = {"policy": policy, "calibration_version": f"s01-committee-v1-{policy}",
                   "status": "experimental_not_approved_for_product", "method": "posterior_score",
                   "models": {k: MODELS[k] for k in ("w2v2-base", "xeus")},
                   "thresholds": thresholds, "interval_max_gap_ms": protocol["interval_max_gap_ms"],
                   "protocol_sha256": sha256(protocol_path), "source_report_sha256": sha256(args.output / "report.json")}
        (args.output / f"{policy}-profile.json").write_text(json.dumps(profile, indent=2) + "\n")
    print(json.dumps({p: {"metrics": r["detection"], "coverage": r["coverage"]}
                      for p, r in report["held_out_validation_speakers"].items()}, indent=2))


if __name__ == "__main__":
    main()
