"""Ejecuta el comité experimental sobre una grabación mediante la demo localhost.

No guarda audio ni modifica perfiles. El resultado son candidatos con cobertura,
no correcciones pedagógicas publicables ni un informe generado por LLM.
"""

import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.request import Request, urlopen

from committee import fuse
from smoke import sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--text", required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    profile = json.loads(args.profile.read_text())
    payload = {"text": args.text, "audio_base64": base64.b64encode(args.audio.read_bytes()).decode()}
    request = Request(f"http://127.0.0.1:{args.port}/api/compare", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=120) as response:
        bundle = json.load(response)
    results = {r["model_key"]: r for r in bundle["results"]}
    result = fuse(results["w2v2-base"], results["xeus"], profile)
    report = {"purpose": "technical_smoke_on_user_audio_no_human_accuracy_label",
              "date": datetime.now(timezone.utc).isoformat(), "audio_file_sha256": sha256(args.audio),
              "profile_sha256": sha256(args.profile), "text": args.text, "result": result,
              "limitations": ["Experimental profile, canonical corpus calibration not validated on these anchor variants.",
                              "No correctness, diagnostic confidence or pedagogical assessment inferred."]}
    args.output.mkdir(parents=True)
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("policy", "opportunities", "evaluated_opportunities", "candidate_count", "status")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
