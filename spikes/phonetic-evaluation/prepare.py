"""Descarga verificable de validación L2-ARCTIC; nunca descarga prueba."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

from smoke import sha256


PROTOCOL = Path(__file__).with_name("protocol.json")


def prepare_speaker(speaker, root, protocol, tree):
    item = next(r for r in tree if r["path"] == speaker + ".zip")
    expected = item["lfs"]["oid"]
    archive = root / (speaker + ".zip")
    if not archive.exists() or sha256(archive) != expected:
        url = (f"https://huggingface.co/datasets/{protocol['dataset']['id']}/resolve/"
               f"{protocol['dataset']['revision']}/{speaker}.zip")
        temporary = archive.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=120) as response, temporary.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                out.write(chunk)
        if sha256(temporary) != expected:
            raise ValueError(f"Checksum incorrecto: {speaker}")
        temporary.replace(archive)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        annotations = [n for n in names if "/annotation/" in n and n.endswith(".TextGrid")]
        if len(annotations) != 150:
            raise ValueError(f"Número inesperado de anotaciones: {speaker}, {len(annotations)}")
        wanted = set(annotations)
        for annotation in annotations:
            base = Path(annotation).stem
            wanted.update(n for n in names if Path(n).stem == base and
                          ("/wav/" in n or "/transcript/" in n))
        for name in sorted(wanted):
            path = root / "extracted" / name
            if not path.resolve().is_relative_to((root / "extracted").resolve()):
                raise ValueError("Ruta de archivo no permitida")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(z.read(name))
    print(f"{speaker}: {len(annotations)} anotaciones; SHA-256 verificado", flush=True)
    return {"speaker": speaker, "split": "validation", "l1": protocol["validation_l1"][speaker],
            "archive_sha256": expected, "annotated_utterances": len(annotations)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/apr/l2-arctic"))
    args = parser.parse_args()
    protocol = json.loads(PROTOCOL.read_text())
    splits = [set(v) for v in protocol["speakers"].values()]
    assert sum(map(len, splits)) == len(set.union(*splits)) == 24
    args.root.mkdir(parents=True, exist_ok=True)
    url = (f"https://huggingface.co/api/datasets/{protocol['dataset']['id']}/tree/"
           f"{protocol['dataset']['revision']}")
    with urllib.request.urlopen(url, timeout=30) as response:
        tree = json.load(response)
    (args.root / "tree.json").write_text(json.dumps(tree, indent=2) + "\n")
    for filename in ["README.original.md", "LICENSE"]:
        url = (f"https://huggingface.co/datasets/{protocol['dataset']['id']}/raw/"
               f"{protocol['dataset']['revision']}/{filename}")
        with urllib.request.urlopen(url, timeout=30) as response:
            (args.root / filename).write_bytes(response.read())
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda s: prepare_speaker(s, args.root, protocol, tree),
                                protocol["speakers"]["validation"]))
    manifest = {"protocol": protocol, "protocol_sha256": sha256(PROTOCOL),
                "speaker_overlap": 0, "speakers_downloaded": results}
    (args.root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
