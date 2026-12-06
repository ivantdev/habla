"""Comprobación reproducible de la demo con una muestra por hablante de validación.

Contrasta salidas sobre el mismo audio; no es prueba final ni evaluación de errores
reales. KoelLabs declara exposición a L2-ARCTIC durante entrenamiento.
"""

import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen

from smoke import sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--root", type=Path, default=Path("data/apr/l2-arctic"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    protocol_path = Path(__file__).with_name("protocol.json")
    protocol = json.loads(protocol_path.read_text())
    manifest_path = args.root / "manifest.json"
    if json.loads(manifest_path.read_text())["protocol_sha256"] != sha256(protocol_path):
        parser.error("Manifiesto incompatible")
    records = []
    for speaker in protocol["speakers"]["validation"]:
        annotations = sorted((args.root / "extracted" / speaker / "annotation").glob("*.TextGrid"))
        if len(annotations) != 150:
            raise ValueError(f"Faltan anotaciones de {speaker}")
        annotation = annotations[0]
        root = annotation.parent.parent
        audio = root / "wav" / (annotation.stem + ".wav")
        transcript = root / "transcript" / (annotation.stem + ".txt")
        text = transcript.read_text().strip()
        request = Request(f"http://127.0.0.1:{args.port}/api/compare",
                          data=json.dumps({"text": text, "audio_base64": base64.b64encode(audio.read_bytes()).decode()}).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
        hashes = {r["audio_sha256_pcm16k"] for r in result["results"] if "error" not in r}
        if len(hashes) != 1 or any("error" in r for r in result["results"]):
            raise ValueError(f"Comparación incompleta: {speaker}/{annotation.stem}")
        records.append({"uid": f"{speaker}/{annotation.stem}", "speaker": speaker,
                        "l1": protocol["validation_l1"][speaker], "audio_sha256": sha256(audio),
                        "transcript_sha256": sha256(transcript), "text": text, **result})
        print(speaker, {r["label"]: r.get("reference_comparison", {}).get("distance") for r in result["results"]}, flush=True)
    summary = {}
    for key in {r["model_key"] for row in records for r in row["results"]}:
        results = [r for row in records for r in row["results"] if r["model_key"] == key]
        comparisons = [r["reference_comparison"] for r in results if "reference_comparison" in r]
        distance = sum(c["distance"] for c in comparisons)
        units = sum(c["reference_units"] for c in comparisons)
        summary[key] = {"model": results[0]["model"], "revision": results[0]["revision"],
                        "utterances": len(results), "compared_utterances": len(comparisons),
                        "distance": distance, "reference_units": units, "distance_rate": distance / units if units else None}
    report = {"purpose": "technical_smoke_not_independent_benchmark_or_test", "date": datetime.now(timezone.utc).isoformat(),
              "command": [sys.executable, *sys.argv], "protocol_sha256": sha256(protocol_path),
              "dataset_manifest_sha256": sha256(manifest_path),
              "source_hashes": {p.name: sha256(p) for p in Path(__file__).parent.glob("*.py")},
              "results": summary, "samples": records,
              "limitations": ["Canonical text is not a human transcription of produced phones.",
                              "KoelLabs declares training on L2-ARCTIC: not an independent quality benchmark.",
                              "Six samples only; no model selection or calibrated confidence implied.",
                              "No final test speakers or SpeechOcean used."]}
    args.output.mkdir(parents=True)
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
