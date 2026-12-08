"""Prepara únicamente los doce hablantes reservados de entrenamiento L2-ARCTIC."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import urllib.request
import zipfile

from smoke import sha256


HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("data/apr/l2-arctic-train"))
    args = p.parse_args()
    protocol = json.loads((HERE / "protocol.json").read_text())
    splits = [set(v) for v in protocol["speakers"].values()]
    if sum(map(len, splits)) != len(set.union(*splits)):
        raise ValueError("Hablantes compartidos entre particiones")
    source = Path("data/apr/l2-arctic")
    tree = json.loads((source / "tree.json").read_text())
    metadata = {}
    for line in (source / "README.original.md").read_text().splitlines():
        fields = line.split('|')
        if len(fields) == 7 and fields[1] in protocol["speakers"]["train"]:
            metadata[fields[1]] = {"l1": fields[3], "annotated_utterances": int(fields[5])}
    if set(metadata) != set(protocol["speakers"]["train"]):
        raise ValueError("Metadatos de hablantes incompletos")
    args.root.mkdir(parents=True, exist_ok=True)

    def prepare(speaker):
        expected = next(r["lfs"]["oid"] for r in tree if r["path"] == speaker + '.zip')
        archive = args.root / (speaker + '.zip')
        if not archive.exists() or sha256(archive) != expected:
            url = f"https://huggingface.co/datasets/{protocol['dataset']['id']}/resolve/{protocol['dataset']['revision']}/{speaker}.zip"
            temporary = archive.with_suffix('.part')
            with urllib.request.urlopen(url, timeout=120) as response, temporary.open('wb') as stream:
                while chunk := response.read(1024 * 1024):
                    stream.write(chunk)
            if sha256(temporary) != expected:
                raise ValueError(f"SHA-256 incompatible: {speaker}")
            temporary.replace(archive)
        with zipfile.ZipFile(archive) as z:
            annotations = [n for n in z.namelist() if '/annotation/' in n and n.endswith('.TextGrid')]
            if len(annotations) != metadata[speaker]["annotated_utterances"]:
                raise ValueError(f"Anotaciones incompletas: {speaker}")
            stems = {Path(n).stem for n in annotations}
            wanted = [n for n in z.namelist() if n in annotations or
                      (Path(n).stem in stems and ('/wav/' in n or '/transcript/' in n))]
            for name in wanted:
                out = args.root / 'extracted' / name
                if not out.resolve().is_relative_to((args.root / 'extracted').resolve()):
                    raise ValueError("Ruta fuera del destino")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(name))
        print(f"{speaker}: {len(annotations)} anotaciones; archivo verificado", flush=True)
        return {"speaker": speaker, "split": "train", **metadata[speaker], "archive_sha256": expected}

    with ThreadPoolExecutor(max_workers=3) as pool:
        speakers = list(pool.map(prepare, protocol["speakers"]["train"]))
    for name in ('LICENSE', 'README.original.md'):
        (args.root / name).write_bytes((source / name).read_bytes())
    manifest = {"protocol_sha256": sha256(HERE / "protocol.json"), "dataset": protocol["dataset"],
                "speaker_overlap": 0, "speakers_downloaded": speakers,
                "source_tree_sha256": sha256(source / "tree.json"),
                "source_readme_sha256": sha256(source / "README.original.md")}
    (args.root / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == "__main__":
    main()
