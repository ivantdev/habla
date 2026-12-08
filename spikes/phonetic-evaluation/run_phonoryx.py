"""Prueba local con el puntuador publicado; sin entrenamiento ni servicios externos."""

import json
from pathlib import Path

import torch

from phonoryx import Phonoryx
from smoke import sha256


def main():
    import argparse
    from datetime import datetime, timezone
    from web_demo import checked_text, decode_audio

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--text", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cuda:1")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    text = checked_text(args.text)
    audio = decode_audio(args.audio.read_bytes())
    torch.set_num_threads(4)
    result = Phonoryx(args.device).analyze(audio, text)
    report = {"purpose": "user_audio_technical_smoke_no_independent_human_label", "date": datetime.now(timezone.utc).isoformat(),
              "audio_file_sha256": sha256(args.audio), "adapter_sha256": sha256(Path(__file__)), "result": result}
    args.output.mkdir(parents=True)
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"word_scores": result["word_scores"], "status": result["status"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
