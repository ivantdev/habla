"""Audita referencia G2P y alineación; no mide detección con etiquetas reasignadas."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

import numpy as np

from evaluate import read_reference
from phonetics import PHONE_IPA, edit_alignment, group_log_probs, score_phones
from smoke import REVISION, sha256


def parse_ipa(raw):
    """Conserva diftongos; descompone tokens compuestos solo si todo tiene mapeo."""
    inventory = {ipa: phone for phone, variants in PHONE_IPA.items() for ipa in variants}
    variants = sorted(inventory, key=len, reverse=True)
    phones, unknown = [], []
    for token in re.split(r"[|\s]+", raw.translate(str.maketrans("", "", "ˈˌ"))):
        if not token:
            continue
        remainder, parts = token, []
        while remainder:
            match = next((ipa for ipa in variants if remainder.startswith(ipa)), None)
            if match is None:
                unknown.append(token)
                break
            parts.append(inventory[match])
            remainder = remainder[len(match):]
        if not remainder:
            phones.extend(parts)
    # Una referencia parcial no se utiliza para alinear ni se presenta como válida.
    return (None if unknown else phones), unknown


def reference_from_text(text):
    if not text.strip():
        raise ValueError("El texto esperado no puede estar vacío")
    raw = subprocess.run(["espeak-ng", "-q", "-v", "en-us", "--ipa=1", "--sep=|", "--stdin"],
                         input=text.strip() + "\n", text=True, capture_output=True, check=True).stdout
    phones, unknown = parse_ipa(raw)
    return {"ipa": raw.strip(), "phones": phones, "unsupported_tokens": unknown}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/apr/l2-arctic"))
    parser.add_argument("--cache", type=Path, default=Path("data/apr/logits/w2v2-base"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    protocol_path = Path(__file__).with_name("protocol.json")
    protocol = json.loads(protocol_path.read_text())
    manifest = json.loads((args.root / "manifest.json").read_text())
    if manifest["protocol_sha256"] != sha256(protocol_path):
        parser.error("El manifiesto no corresponde al protocolo vigente")
    args.output.mkdir(parents=True)
    records, unknown, canonical_count, distance = [], Counter(), 0, 0
    for speaker in protocol["speakers"]["validation"]:
        paths = sorted((args.root / "extracted" / speaker / "annotation").glob("*.TextGrid"))
        if len(paths) != 150:
            raise ValueError(f"Faltan anotaciones de {speaker}")
        for annotation in paths:
            base = annotation.parent.parent
            transcript = base / "transcript" / (annotation.stem + ".txt")
            generated = reference_from_text(transcript.read_text())
            row = {"uid": f"{speaker}/{annotation.stem}", "text_sha256": sha256(transcript), **generated}
            unknown.update(generated["unsupported_tokens"])
            if generated["phones"] is not None:
                canonical, _ = read_reference(annotation)
                expected = [unit["expected"] for unit in canonical]
                _, _, edits = edit_alignment(expected, generated["phones"])
                canonical_count += len(expected)
                distance += edits
                row.update(canonical_phones=expected, reference_edit_distance=edits)
                with np.load(args.cache / speaker / (annotation.stem + ".npz"), allow_pickle=False) as saved:
                    if str(saved["revision"]) != REVISION or str(saved["audio_sha256"]) != sha256(base / "wav" / (annotation.stem + ".wav")):
                        raise ValueError(f"Caché incompatible: {row['uid']}")
                    logp = group_log_probs(saved["logits"], json.loads(str(saved["vocab"])))
                    try:
                        units, _, _ = score_phones(logp, generated["phones"], float(saved["duration"]))
                        row["alignment"] = "succeeded"
                        row["g2p_units"] = len(units)
                    except ValueError as error:
                        row.update(alignment="failed", reason=str(error))
            records.append(row)
        print(f"{speaker}: {len(paths)} referencias comprobadas", flush=True)
    (args.output / "utterances.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
    report = {"purpose": "reference_transfer_audit_not_detection_accuracy_or_pedagogical_acceptance",
              "date": datetime.now(timezone.utc).isoformat(), "command": [sys.executable, *sys.argv],
              "g2p": subprocess.run(["espeak-ng", "--version"], text=True, capture_output=True, check=True).stdout.strip(),
              "voice": "en-us", "protocol_sha256": sha256(protocol_path),
              "source_hashes": {p.name: sha256(p) for p in Path(__file__).parent.glob("*.py")},
              "dataset_manifest_sha256": sha256(args.root / "manifest.json"),
              "model_revision": REVISION,
              "utterances": len(records), "fully_mapped": sum(r["phones"] is not None for r in records),
              "unsupported_tokens": dict(unknown),
              "exact_reference_matches": sum(r.get("reference_edit_distance") == 0 for r in records),
              "reference_comparison_denominator": canonical_count, "reference_edit_distance": distance,
              "alignment_successes": sum(r.get("alignment") == "succeeded" for r in records),
              "alignment_failures": sum(r.get("alignment") == "failed" for r in records),
              "limits": "Reference differences include acceptable variants, reductions and G2P errors. No detection metrics: human labels cannot be reassigned across changed opportunities. No final test speakers used."}
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
