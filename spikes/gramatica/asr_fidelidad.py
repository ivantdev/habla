"""Pista ASR: ¿sobreviven los errores del estudiante a la transcripción?

Cada turno del estudiante con errores anotados se sintetiza con Piper (voz estadounidense,
texto con los errores) y se transcribe con whisper-server en varias configuraciones. Para cada
error del gold se mira si el fragmento dicho aparece en la transcripción (conservado), si
aparece la corrección en su lugar (normalizado por el ASR) o ninguna de las dos (otro).

Limitación: la voz sintética pronuncia perfecto; con acento L2 real el ASR tiene más motivos
para "arreglar" la frase. Mide el sesgo del modelo de lenguaje del ASR, no el acento.

Uso (con whisper-server en :8082, `./servidores.sh gemma12 asr` o el de la rama del MVP):
  ~/modelos-habla/venv/bin/python asr_fidelidad.py --label whisper-turbo

Con Cohere Transcribe 2.0 (transformers de main, entorno `venv-voz` con piper-tts instalado):
  CUDA_VISIBLE_DEVICES=0 ~/modelos-habla/venv-voz/bin/python asr_fidelidad.py --motor cohere-nano --label cohere-nano
"""

import argparse
import io
import json
import re
import wave
from datetime import datetime
from pathlib import Path

import httpx
import numpy as np
from piper import PiperVoice

from corpus import cargar

AQUI = Path(__file__).parent
MODELOS = Path.home() / "modelos-habla/modelos"
PROMPT_APRENDIZ = ("Um, yesterday I go to the park with my friend and we eat a ice cream. "
                   "He have two dogs and the people is very nice. I am agree with you.")
VARIANTES = {
    "base": {"temperature": "0.0", "beam_size": "-1", "prompt": ""},
    "beam5": {"temperature": "0.0", "beam_size": "5", "prompt": ""},
    "prompt_aprendiz": {"temperature": "0.0", "beam_size": "-1", "prompt": PROMPT_APRENDIZ},
}
VARIANTES_COHERE = {"verbatim": {"transcript_mode": "verbatim"}, "clean": {"transcript_mode": "clean"}}
COHERE = {"cohere-nano": "cohere-transcribe-2.0-nano", "cohere-2b": "cohere-transcribe-2.0"}


UNIDADES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
DECENAS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def en_palabras(n: int) -> str:
    if n < 20:
        return UNIDADES[n]
    if n < 100:
        return DECENAS[n // 10 - 2] + ("" if n % 10 == 0 else " " + UNIDADES[n % 10])
    return str(n)


def normal(texto: str) -> str:
    """Minúsculas, sin puntuación ni guiones y con los números 0-99 en palabras (Whisper escribe 30, el gold thirty)."""
    texto = re.sub(r"\b\d{1,2}\b", lambda m: en_palabras(int(m.group())), texto.lower().replace("’", "'").replace("-", " "))
    return " " + " ".join(re.findall(r"[a-z0-9']+", texto)) + " "


def sintetizar(voz: PiperVoice, texto: str) -> bytes:
    trozos = list(voz.synthesize(texto))
    pcm = np.frombuffer(b"".join(c.audio_int16_bytes for c in trozos), dtype=np.int16).astype(np.float32)
    sr = trozos[0].sample_rate
    t16 = np.arange(0, len(pcm) / sr, 1 / 16000)
    pcm16 = np.interp(t16, np.arange(len(pcm)) / sr, pcm).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm16.tobytes())
    return buf.getvalue()


def transcribir(url: str, wav: bytes, params: dict) -> str:
    # whisper-server guarda los parámetros entre peticiones: se envían todos cada vez.
    r = httpx.post(f"{url}/inference", timeout=120, files={"file": ("a.wav", wav, "audio/wav")},
                   data={"language": "en", "response_format": "json", "temperature_inc": "0.2", **params})
    r.raise_for_status()
    return r.json()["text"].strip()


class Cohere:
    """Cohere Transcribe 2.0 local; `use_kernels=False` evita descargar núcleos compilados del Hub."""

    def __init__(self, carpeta: str):
        import torch
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
        ruta = str(MODELOS / carpeta)
        self.proc = AutoProcessor.from_pretrained(ruta)
        self.model = AutoModelForSpeechSeq2Seq.from_pretrained(ruta, dtype=torch.bfloat16, device_map="cuda:0",
                                                               use_kernels=False).eval()

    def __call__(self, wav: bytes, params: dict) -> str:
        with wave.open(io.BytesIO(wav)) as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        inp = self.proc.apply_transcription_request(audio, language="en", **params).to(
            self.model.device, dtype=self.model.dtype)
        out = self.model.generate(**inp)
        return self.proc.decode(out, skip_special_tokens=True, audio_chunk_index=inp["audio_chunk_index"])[0].strip()


def clasificar(g: dict, transcripcion: str) -> str:
    t = normal(transcripcion)
    if normal(g["quote"]) in t:
        return "conservado"
    if g["correction"] and normal(g["correction"]) in t:
        return "normalizado"
    return "otro"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--label", required=True)
    p.add_argument("--corpus", default=str(AQUI / "corpus/sintetico.txt"))
    p.add_argument("--whisper-url", default="http://127.0.0.1:8082")
    p.add_argument("--voz", default="en_US-lessac-medium")
    p.add_argument("--motor", choices=["whisper", *COHERE], default="whisper")
    args = p.parse_args()
    if args.motor == "whisper":
        variantes = VARIANTES
        motor = lambda wav, params: transcribir(args.whisper_url, wav, params)  # noqa: E731
    else:
        variantes, motor = VARIANTES_COHERE, Cohere(COHERE[args.motor])

    voz = PiperVoice.load(str(MODELOS / f"{args.voz}.onnx"))
    sesiones = cargar(args.corpus)
    filas = []
    for s in sesiones:
        for t in s["turns"]:
            golds = [g for g in s["gold"] if g["turn_id"] == t["id"]]
            if t["speaker"] != "student" or not golds:
                continue
            wav = sintetizar(voz, t["text"])
            for nombre, params in variantes.items():
                tr = motor(wav, params)
                for g in golds:
                    filas.append({"variante": nombre, "turn_id": t["id"], "texto": t["text"], "transcripcion": tr,
                                  "quote": g["quote"], "correction": g["correction"], "tier": g["tier"],
                                  "category": g["category"], "resultado": clasificar(g, tr)})
        print(s["id"], flush=True)

    md = [f"# Fidelidad del ASR: {args.label}", "", f"- Fecha: {datetime.now():%Y-%m-%d %H:%M}",
          f"- Voz: {args.voz}; motor: {args.motor}" + (f" en {args.whisper_url}" if args.motor == "whisper" else ""),
          f"- Prompt de aprendiz (solo whisper): «{PROMPT_APRENDIZ}»", "",
          "| Variante | Errores | Conservados | Normalizados | Otro | Aceptables conservados |", "|---|---|---|---|---|---|"]
    for nombre in variantes:
        err = [f for f in filas if f["variante"] == nombre and f["tier"] != "aceptable"]
        ace = [f for f in filas if f["variante"] == nombre and f["tier"] == "aceptable"]
        c = {k: sum(f["resultado"] == k for f in err) for k in ("conservado", "normalizado", "otro")}
        md.append(f"| {nombre} | {len(err)} | {c['conservado']} ({c['conservado'] / len(err):.0%}) | "
                  f"{c['normalizado']} | {c['otro']} | {sum(f['resultado'] == 'conservado' for f in ace)}/{len(ace)} |")
    md += ["", "## Errores no conservados", "", "| Variante | Turno | Dicho | Transcripción | Resultado |", "|---|---|---|---|---|"]
    md += [f"| {f['variante']} | {f['turn_id']} | «{f['quote']}» | {f['transcripcion']} | {f['resultado']} |"
           for f in filas if f["resultado"] != "conservado" and f["tier"] != "aceptable"]
    out = AQUI / "out"
    out.mkdir(exist_ok=True)
    base = out / f"asr-{args.label}-{datetime.now():%Y%m%d-%H%M%S}"
    base.with_suffix(".json").write_text(json.dumps(filas, ensure_ascii=False, indent=1))
    base.with_suffix(".md").write_text("\n".join(md) + "\n")
    print("\n".join(md[6:6 + len(variantes) + 2]))
    print(f"guardado {base}.md")


if __name__ == "__main__":
    main()
