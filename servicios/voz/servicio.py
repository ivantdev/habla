"""Servicio local de voz del MVP: STT (Cohere Transcribe 2.0), TTS (Libra-TTS) y fonética (XLSR + eSpeak NG).

Corre aparte de la API de ¡Habla! porque necesita torch y la rama main de transformers (entorno `venv-voz`,
ver README.md). La API lo llama por HTTP en 127.0.0.1.

La GPU de cada modelo se elige con CUDA_VISIBLE_DEVICES y los dispositivos lógicos de abajo. Libra-TTS
ignora `torch.cuda.set_device` y usa siempre `cuda:0`, así que su GPU debe ser la primera visible.

La fonética reutiliza el código experimental de Ivan (spikes/phonetic-evaluation, rama
ivan/s01-calibrador-local) sin modificarlo: decodificación CTC libre (`recognition.ctc_symbols`),
normalización y segmentos de `pronunciation`, sobre el inventario experimental. La IPA de referencia
sale de eSpeak NG y un léxico pequeño de variantes con procedencia. Devuelve por separado la referencia,
los segmentos comparados y lo que oye el reconocedor; no una nota ni un diagnóstico validado
(docs/experiments/COMITE-APR.md).
"""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

import numpy as np
import torch
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "spikes/phonetic-evaluation"))
from phonetics import PHONE_IPA, edit_alignment  # noqa: E402
from recognition import ctc_symbols  # noqa: E402
from pronunciation import atoms, compare, excluded, is_filler, lexical_variants, symbols  # noqa: E402

MODELOS = Path(os.getenv("VOZ_MODELOS", Path.home() / "modelos-habla/modelos"))
ASR = {"nano": "cohere-transcribe-2.0-nano", "2b": "cohere-transcribe-2.0"}[os.getenv("VOZ_ASR", "nano")]
DISPOSITIVO_ASR = os.getenv("VOZ_DISPOSITIVO_ASR", "cuda:0")
DISPOSITIVO_FONETICA = os.getenv("VOZ_DISPOSITIVO_FONETICA", DISPOSITIVO_ASR)
VOZ_TUTOR = os.getenv("VOZ_TUTOR", "nina")
FONETICA = "wav2vec2-xlsr-53-espeak-cv-ft"  # Apache-2.0, revisión 2c73378 (la de Ivan)
TASA = 16_000
MARCO_S = 0.02  # paso de los logits de wav2vec2
ESPEAK = shutil.which("espeak-ng")
ESPEAK_PIPER = None  # respaldo sin sudo: la libespeak-ng que trae piper-tts (no siempre es la versión 1.52)
if not ESPEAK:
    try:
        import piper
        from piper import espeakbridge as ESPEAK_PIPER
        ESPEAK_PIPER.initialize(str(Path(piper.__file__).parent / "espeak-ng-data"))
        ESPEAK_PIPER.set_voice("en-us")
    except ImportError:
        ESPEAK_PIPER = None


class Modelos:
    def __init__(self):
        from libra_tts import LibraTTS
        from transformers import (AutoFeatureExtractor, AutoModelForCTC, AutoModelForSpeechSeq2Seq,
                                  AutoProcessor, AutoTokenizer)

        self.tts = LibraTTS(model=str(MODELOS / "Libra-TTS"), backend="cuda")
        self.tts.synthesize("Warm up.", voice=VOZ_TUTOR, lang="en")
        self.tts_rate = self.tts.sample_rate

        self.asr_proc = AutoProcessor.from_pretrained(str(MODELOS / ASR))
        # use_kernels=False: sin él, transformers descarga y ejecuta núcleos compilados del Hub.
        self.asr = AutoModelForSpeechSeq2Seq.from_pretrained(
            str(MODELOS / ASR), dtype=torch.bfloat16, device_map=DISPOSITIVO_ASR, use_kernels=False).eval()

        ruta = str(MODELOS / FONETICA)
        self.fon_extractor = AutoFeatureExtractor.from_pretrained(ruta)
        self.fon_vocab = AutoTokenizer.from_pretrained(ruta).get_vocab()
        self.fon = AutoModelForCTC.from_pretrained(ruta, dtype=torch.float16).eval().to(DISPOSITIVO_FONETICA)
        self.fon_blank = self.fon.config.pad_token_id

        self.cerrojos = {nombre: threading.Lock() for nombre in ("tts", "asr", "fon")}
        silencio = np.zeros(TASA, dtype=np.float32)
        self.transcribir(silencio)
        self.logits(silencio)

    def transcribir(self, audio: np.ndarray) -> dict:
        with self.cerrojos["asr"], torch.inference_mode():
            inp = self.asr_proc.apply_transcription_request(audio, language="en", transcript_mode="verbatim").to(
                self.asr.device, dtype=self.asr.dtype)
            out = self.asr.generate(**inp, return_alignment_logits=True)
            texto = self.asr_proc.decode(out.sequences, skip_special_tokens=True)
            tiempos = self.asr_proc.align_word_timestamps(
                texto, out.alignment_logits, inp["attention_mask"], language="en",
                audio_chunk_index=inp["audio_chunk_index"])
        palabras = [{"text": w["text"], "start": float(w["timestamp"][0]), "end": float(w["timestamp"][1])}
                    for w in tiempos[0]["chunks"]]
        return {"text": texto[0].strip(), "words": palabras}

    def sintetizar(self, texto: str, lento: bool) -> np.ndarray:
        """Libra comparte GPU con llama-server y le queda poco margen. Si se queda sin memoria, libera la caché y
        reintenta; si vuelve a fallar, sintetiza la frase en dos mitades (pide menos memoria a la vez)."""
        estilo = {"style": "calm", "pace": "slow"} if lento else {}
        with self.cerrojos["tts"]:
            try:
                return self.tts.synthesize(texto, voice=VOZ_TUTOR, lang="en", **estilo)
            except torch.OutOfMemoryError:
                print(f"tts_sin_memoria palabras={len(texto.split())}; se reintenta", flush=True)
                torch.cuda.empty_cache()
            try:
                return self.tts.synthesize(texto, voice=VOZ_TUTOR, lang="en", **estilo)
            except torch.OutOfMemoryError:
                torch.cuda.empty_cache()
                palabras = texto.split()
                if len(palabras) < 4:
                    raise
                mitad = len(palabras) // 2
                partes = [" ".join(palabras[:mitad]), " ".join(palabras[mitad:])]
                print(f"tts_sin_memoria palabras={len(palabras)}; se sintetiza en dos partes", flush=True)
                return np.concatenate([self.tts.synthesize(parte, voice=VOZ_TUTOR, lang="en", **estilo)
                                       for parte in partes])

    def logits(self, audio: np.ndarray) -> np.ndarray:
        audio = np.pad(audio, (0, max(0, TASA // 10 - len(audio))))  # XLSR falla con menos de unos 25 ms
        with self.cerrojos["fon"], torch.inference_mode():
            entrada = self.fon_extractor(audio, sampling_rate=TASA, return_tensors="pt").input_values
            return self.fon(entrada.to(DISPOSITIVO_FONETICA, torch.float16)).logits[0].float().cpu().numpy()

    def ipa_libre(self, logits: np.ndarray) -> str:
        return "".join(ctc_symbols(logits, self.fon_vocab, self.fon_blank))


# ---- IPA esperada (copiado de spikes/phonetic-evaluation/audit_g2p.py, Ivan) ----

INVENTARIO = {ipa: phone for phone, variants in PHONE_IPA.items() for ipa in variants}
VARIANTES = sorted(INVENTARIO, key=len, reverse=True)


def parse_ipa(raw: str):
    """Conserva diftongos; descompone tokens compuestos solo si todo tiene mapeo."""
    phones, unknown = [], []
    for token in re.split(r"[|\s]+", raw.translate(str.maketrans("", "", "ˈˌ"))):
        if not token:
            continue
        remainder, parts = token, []
        while remainder:
            match = next((ipa for ipa in VARIANTES if remainder.startswith(ipa)), None)
            if match is None:
                unknown.append(token)
                break
            parts.append(INVENTARIO[match])
            remainder = remainder[len(match):]
        if not remainder:
            phones.extend(parts)
    return (None if unknown else phones), unknown


def referencia_espeak(texto: str) -> str:
    if not ESPEAK:
        return " ".join(f for f, _, _ in ESPEAK_PIPER.get_phonemes(texto))
    # El salto de línea final evita que eSpeak 1.52 pronuncie mal la última palabra (TRANSFERENCIA-G2P.md).
    raw = subprocess.run([ESPEAK, "-q", "-v", "en-us", "--ipa=1", "--sep=|", "--stdin"],
                         input=texto + "\n", text=True, capture_output=True, check=True).stdout
    return raw


def ipa_esperada(palabra: str) -> tuple[str, list[str] | None]:
    raw = referencia_espeak(palabra)
    return raw.strip().replace("|", "").translate(str.maketrans("", "", "ˈˌ")), parse_ipa(raw)[0]


def referencias_contextuales(palabras: list[str], aisladas: list[str]) -> list[str] | None:
    """Solo se asigna la frase a palabras si sus fronteras se conservan.

    Números, contracciones y palabras unidas pueden cambiar el número de grupos.
    Además se rechaza una asignación que se aleje más de una unidad de cualquier
    referencia aislada. Es una comprobación conservadora, no alineación validada.
    """
    grupos = referencia_espeak(" ".join(palabras)).strip().split()
    if len(grupos) != len(palabras):
        return None
    for palabra, grupo, aislada in zip(palabras, grupos, aisladas):
        if is_filler(palabra):
            continue
        referencias = [aislada, *lexical_variants(palabra)]
        if min(edit_alignment(atoms(symbols(r))[0], atoms(symbols(grupo))[0])[2] for r in referencias) > 1:
            return None
    return [g.replace("|", "").translate(str.maketrans("", "", "ˈˌ")) for g in grupos]


def comparar_palabras(m: Modelos, audio: np.ndarray, palabras: list[dict]) -> list[dict]:
    """Por palabra: IPA esperada (eSpeak sobre el texto del STT) frente a la IPA libre del tramo de la palabra.

    La palabra se ubica con las marcas de tiempo del STT. `diferencias` es la distancia de edición entre
    átomos ingleses normalizados (como `recognition.compare_reference`); no es confianza ni nota.
    """
    logits = m.logits(audio)
    filas = []
    palabras = [w for w in palabras if re.search(r"[A-Za-z0-9]", w["text"])]
    textos = [re.sub(r"[^A-Za-z0-9']", "", w["text"]).lower() for w in palabras]
    aisladas = ["" if is_filler(t) else ipa_esperada(t)[0] for t in textos] if ESPEAK or ESPEAK_PIPER else []
    contexto = referencias_contextuales(textos, aisladas) if aisladas else None
    for i, w in enumerate(palabras):
        ini = max(0, int(w["start"] / MARCO_S))
        fin = min(len(logits), int(np.ceil(w["end"] / MARCO_S)))
        simbolos = ctc_symbols(logits[ini:fin], m.fon_vocab, m.fon_blank) if fin > ini else []
        if is_filler(textos[i]):
            filas.append({"word": w["text"], "start": w["start"], "end": w["end"], **excluded(simbolos)})
            continue
        referencias = ([{"ipa": contexto[i], "source": "espeak-context"}] if contexto else [])
        if aisladas:
            referencias.append({"ipa": aisladas[i], "source": "espeak-word"})
        referencias.extend({"ipa": ipa, "source": "cmudict-1.1.3"} for ipa in lexical_variants(textos[i]))
        filas.append({"word": w["text"], "start": w["start"], "end": w["end"],
                      **compare(simbolos, referencias)})
    return filas


def comparar(simbolos: list[str], texto: str) -> dict:
    """IPA oída frente a la esperada para `texto`. `differences` es la distancia de edición entre átomos ingleses
    normalizados (como `recognition.compare_reference`); no es confianza ni nota."""
    if is_filler(texto):
        return excluded(simbolos)
    referencias = []
    if ESPEAK or ESPEAK_PIPER:
        referencias.append({"ipa": ipa_esperada(texto)[0], "source": "espeak-context"})
    referencias.extend({"ipa": ipa, "source": "cmudict-1.1.3"} for ipa in lexical_variants(texto))
    return compare(simbolos, referencias)


def comparar_frase(m: Modelos, audio: np.ndarray, texto: str) -> dict:
    """Repetición de la corrección: toda la IPA oída frente a la esperada para la forma correcta."""
    limpio = " ".join(re.sub(r"[^A-Za-z0-9' ]", " ", texto).lower().split())
    return {"word": texto, **comparar(ctc_symbols(m.logits(audio), m.fon_vocab, m.fon_blank), limpio)}


# ---- API ----

modelos: Modelos | None = None


@asynccontextmanager
async def cargar(_app):
    global modelos
    inicio = time.perf_counter()
    modelos = Modelos()
    print(f"modelos listos en {time.perf_counter() - inicio:.1f} s; asr={ASR} espeak={ESPEAK or ESPEAK_PIPER}", flush=True)
    yield


app = FastAPI(title="¡Habla! servicio de voz", lifespan=cargar)


@app.middleware("http")
async def solo_local(request: Request, call_next):
    """Solo la API local: un navegador manda `Origin` y una página ajena no debe poder usar la GPU."""
    if request.headers.get("origin") or request.headers.get("host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
        return Response(status_code=403)
    return await call_next(request)


def pcm(cuerpo: bytes) -> np.ndarray:
    if len(cuerpo) % 2 or not cuerpo:
        raise HTTPException(400, "Se espera PCM s16le mono a 16 kHz.")
    return np.frombuffer(cuerpo, dtype="<i2").astype(np.float32) / 32768


@app.get("/salud")
def salud():
    return {"asr": ASR, "fonetica": FONETICA, "espeak": "espeak-ng" if ESPEAK else ("piper" if ESPEAK_PIPER else None), "tts_rate": modelos.tts_rate}


@app.post("/asr")
async def asr(request: Request):
    """Cuerpo: PCM s16le 16 kHz. Devuelve el texto literal (verbatim) y las palabras con tiempos."""
    audio = pcm(await request.body())
    return await _hilo("asr", modelos.transcribir, audio)


class PedidoTTS(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    slow: bool = False
    rate: int = Field(ge=8000, le=48000)


@app.post("/tts")
async def tts(pedido: PedidoTTS):
    """Devuelve PCM s16le mono a `rate` Hz (se remuestrea desde los 24 kHz de Libra)."""
    audio = await _hilo("tts", modelos.sintetizar, pedido.text, pedido.slow)
    if pedido.rate != modelos.tts_rate:
        x = np.arange(0, len(audio), modelos.tts_rate / pedido.rate)
        audio = np.interp(x, np.arange(len(audio)), audio)
    return Response((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes(), media_type="application/octet-stream")


@app.post("/fonetica/libre")
async def fonetica_libre(request: Request):
    """IPA que oye el reconocedor en el audio recibido (decodificación CTC libre, sin texto)."""
    audio = pcm(await request.body())
    logits = await _hilo("fon", modelos.logits, audio)
    return {"ipa": modelos.ipa_libre(logits)}


class PedidoPalabras(BaseModel):
    pcm_b64: str
    words: list[dict]


@app.post("/fonetica/palabras")
async def fonetica_palabras(pedido: PedidoPalabras):
    audio = pcm(base64.b64decode(pedido.pcm_b64))
    return {"words": await _hilo("fon", comparar_palabras, modelos, audio, pedido.words)}


# Un hilo fijo por modelo. Con el grupo genérico de asyncio (hasta ~28 hilos), cada hilo nuevo que toca la GPU
# crea su propio contexto de cuBLAS con memoria reservada: la VRAM crecía durante la sesión hasta que Libra-TTS,
# que comparte GPU con llama-server, se quedaba sin memoria (CUBLAS_STATUS_ALLOC_FAILED / OutOfMemoryError).
EJECUTORES = {clave: ThreadPoolExecutor(1, thread_name_prefix=clave) for clave in ("asr", "tts", "fon")}


async def _hilo(clave: str, funcion, *args):
    return await asyncio.get_running_loop().run_in_executor(EJECUTORES[clave], funcion, *args)


class PedidoFrase(BaseModel):
    pcm_b64: str
    text: str


@app.post("/fonetica/frase")
async def fonetica_frase(pedido: PedidoFrase):
    audio = pcm(base64.b64decode(pedido.pcm_b64))
    return await _hilo("fon", comparar_frase, modelos, audio, pedido.text)
