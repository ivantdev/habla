"""Pista ASR con habla L2 real: ¿sobreviven los errores a Whisper? (Speak & Improve 2025)

Transcribe el audio de cada respuesta de la muestra de sandi.py y, para cada error del gold, busca
en la transcripción la ventana «palabra anterior + lo dicho + palabra siguiente» (conservado), la
misma ventana con la corrección (normalizado) o ninguna (otro). Las palabras sueltas no bastan:
en una respuesta de un minuto «is» o «in» aparecen en cualquier parte.

Control: el mismo tipo de ventana de 3 palabras sobre tramos sin errores. Si el control también
se pierde, la causa es el reconocimiento en general (acento, ruido, disfluencias), no la
normalización de errores.

Las salidas citan el corpus: quedan en out/ (no versionado) y no se publican (licencia de S&I).
Uso (whisper-server en :8082):
  python asr_sandi.py --corpus <derivados>/sandi-dev-A2B1-50.txt \
      --audio ~/modelos-habla/datos/speak-improve-2025/sandi-corpus-2025/data/flac/dev/01 --label turbo
"""

import argparse
import io
import json
import re
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf

from asr_fidelidad import PROMPT_APRENDIZ, normal, transcribir
from corpus import cargar

AQUI = Path(__file__).parent
VARIANTES = {
    "base": {"temperature": "0.0", "beam_size": "-1", "prompt": ""},
    "prompt_aprendiz": {"temperature": "0.0", "beam_size": "-1", "prompt": PROMPT_APRENDIZ},
}


def wav16k(ruta: Path) -> bytes:
    audio, sr = sf.read(ruta, dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if sr != 16000:
        t = np.arange(0, len(audio) / sr, 1 / 16000)
        audio = np.interp(t, np.arange(len(audio)) / sr, audio)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def palabras(texto: str, a: int, b: int) -> tuple[str, str]:
    """Palabra anterior y siguiente al tramo [a, b) del texto."""
    antes, despues = texto[:a].split(), texto[b:].split()
    return (antes[-1] if antes else ""), (despues[0] if despues else "")


def clasificar(texto: str, g: dict, hip: str) -> str:
    izq, der = palabras(texto, g["start"], g["end"])
    correccion = "" if g["correction"] == "(omitir)" else g["correction"]
    if normal(f"{izq} {g['quote']} {der}") in hip:
        return "conservado"
    if normal(f"{izq} {correccion} {der}") in hip:
        return "normalizado"
    return "otro"


def control(texto: str, golds: list[dict], hip: str) -> tuple[int, int]:
    """Ventanas de 3 palabras que no tocan ningún error: cuántas hay y cuántas aparecen."""
    tokens = [(m.start(), m.end()) for m in re.finditer(r"\S+", texto)]
    total = hallados = 0
    for i in range(len(tokens) - 2):
        a, b = tokens[i][0], tokens[i + 2][1]
        if any(a < g["end"] and g["start"] < b for g in golds):
            continue
        total += 1
        hallados += normal(texto[a:b]) in hip
    return total, hallados


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--label", required=True)
    p.add_argument("--corpus", required=True, help="salida de sandi.py; al lado debe estar su .audio.json")
    p.add_argument("--audio", required=True, help="carpeta con los .flac de S&I")
    p.add_argument("--whisper-url", default="http://127.0.0.1:8082")
    p.add_argument("--max-turnos", type=int, default=0, help="0 = todos")
    args = p.parse_args()

    mapa = json.loads(Path(args.corpus).with_suffix(".audio.json").read_text())
    sesiones = cargar(args.corpus)
    filas, controles, n = [], {v: [0, 0] for v in VARIANTES}, 0
    for s in sesiones:
        for t in s["turns"]:
            golds = [g for g in s["gold"] if g["turn_id"] == t["id"]]
            if t["speaker"] != "student" or not golds:
                continue
            if args.max_turnos and n >= args.max_turnos:
                break
            n += 1
            wav = wav16k(Path(args.audio) / f"{mapa[t['id']]}.flac")
            for nombre, params in VARIANTES.items():
                tr = transcribir(args.whisper_url, wav, params)
                hip = normal(tr)
                tot, hall = control(t["text"], golds, hip)
                controles[nombre][0] += tot
                controles[nombre][1] += hall
                for g in golds:
                    filas.append({"variante": nombre, "turn_id": t["id"], "nivel": s["level"], "quote": g["quote"],
                                  "correction": g["correction"], "category": g["category"], "tipo": g["note"],
                                  "resultado": clasificar(t["text"], g, hip), "transcripcion": tr})
        print(s["id"], flush=True)

    md = [f"# Fidelidad del ASR con S&I: {args.label}", "", f"- Fecha: {datetime.now():%Y-%m-%d %H:%M}",
          f"- Corpus: `{args.corpus}` ({n} respuestas con errores)", f"- whisper-server en {args.whisper_url}", "",
          "| Variante | Errores | Conservados | Normalizados | Otro | Control (ventanas sin error) |",
          "|---|---|---|---|---|---|"]
    for nombre in VARIANTES:
        err = [f for f in filas if f["variante"] == nombre]
        c = {k: sum(f["resultado"] == k for f in err) for k in ("conservado", "normalizado", "otro")}
        tot, hall = controles[nombre]
        md.append(f"| {nombre} | {len(err)} | {c['conservado']} ({c['conservado'] / len(err):.0%}) | "
                  f"{c['normalizado']} ({c['normalizado'] / len(err):.0%}) | {c['otro']} | {hall}/{tot} ({hall / tot:.0%}) |")
    md += ["", "## Normalizados por tipo ERRANT (variante base)", ""]
    base = [f for f in filas if f["variante"] == "base"]
    tipos = sorted({f["tipo"] for f in base}, key=lambda k: -sum(f["tipo"] == k for f in base))
    md += [f"- {k}: {sum(f['tipo'] == k and f['resultado'] == 'normalizado' for f in base)} de "
           f"{sum(f['tipo'] == k for f in base)}" for k in tipos[:15]]
    out = AQUI / "out"
    out.mkdir(exist_ok=True)
    ruta = out / f"asr-sandi-{args.label}-{datetime.now():%Y%m%d-%H%M%S}"
    ruta.with_suffix(".json").write_text(json.dumps({"controles": controles, "filas": filas}, ensure_ascii=False, indent=1))
    ruta.with_suffix(".md").write_text("\n".join(md) + "\n")
    print("\n".join(md[6:]))
    print(f"guardado {ruta}.md")


if __name__ == "__main__":
    main()
