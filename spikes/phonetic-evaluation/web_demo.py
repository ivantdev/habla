"""SPEC-01/SPEC-08: banco local de micrófono, separado de las interfaces del MVP."""

import argparse
import base64
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import subprocess
import threading
import time
from urllib.parse import urlsplit

import numpy as np
import torch
from transformers import AutoFeatureExtractor, AutoModelForCTC, AutoTokenizer

from audit_g2p import reference_from_text
from phonetics import PHONE_IPA, group_log_probs, score_phones
from smoke import MODEL_ID, REVISION
from recognition import compare_reference, ctc_symbols
from xeus import XEUS_ID, XEUS_REVISION, load_xeus, score_xeus


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAX_BODY = 6 * 1024 * 1024
MAX_SECONDS = 20
DEMO_MODELS = {
    "xeus": {"id": XEUS_ID, "revision": XEUS_REVISION, "label": "PhoneticXEUS", "license": "CC-BY-NC-SA-4.0"},
    "koel": {"id": "KoelLabs/xlsr-english-01", "revision": "67d248e15989203d3538ae04e8d2cf44f5b3edad", "label": "KoelLabs English", "license": "AGPL-3.0"},
    "w2v2-base": {"id": MODEL_ID, "revision": REVISION, "label": "XLSR · base anterior", "license": "Apache-2.0"},
}


def checked_text(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 180:
        raise ValueError("Escribe una frase en inglés de hasta 180 caracteres.")
    if not any(c.isascii() and c.isalpha() for c in value) or any(ord(c) < 32 for c in value):
        raise ValueError("La frase debe contener texto en inglés, sin caracteres de control.")
    return value.strip()


def decode_audio(data):
    if not data or len(data) > 4 * 1024 * 1024:
        raise ValueError("La grabación está vacía o supera 4 MB.")
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "pipe", "-i", "pipe:0",
         "-vn", "-t", str(MAX_SECONDS + 1), "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"],
        input=data, capture_output=True, timeout=15, check=False)
    if result.returncode or not result.stdout:
        raise ValueError("No se pudo abrir el audio. Graba otra vez o carga un WAV/WebM/OGG.")
    audio = np.frombuffer(result.stdout, dtype="<f4").copy()
    if not np.isfinite(audio).all() or not .25 <= len(audio) / 16000 <= MAX_SECONDS:
        raise ValueError(f"La grabación debe durar entre 0,25 y {MAX_SECONDS} segundos.")
    return audio


def reference(text):
    result = reference_from_text(checked_text(text))
    # Para mostrar cada unidad se conserva la variante de la referencia (/ə/, /ʌ/,
    # longitud, etc.); las agrupaciones ARPAbet solo sirven para puntuar.
    variants = sorted({v for values in PHONE_IPA.values() for v in values}, key=len, reverse=True)
    symbols = re.findall("|".join(re.escape(v) for v in variants), result["ipa"].translate(str.maketrans("", "", "ˈˌ"))) if result["phones"] is not None else None
    return {**result, "ipa": result["ipa"].replace("|", ""), "unit_ipa": symbols}


class Engine:
    def __init__(self, device, model_key="xeus"):
        self.key = model_key
        self.config = DEMO_MODELS[model_key]
        self.device = torch.device(device)
        if self.device.type == "cuda":
            if not torch.cuda.is_available():
                raise RuntimeError("CUDA no disponible en este contexto; usa --device cpu.")
            torch.cuda.set_device(self.device)
        if model_key == "xeus":
            self.model, self.vocab = load_xeus(self.device)
            self.extractor = None
            self.blank_id = self.vocab["<blank>"]
        else:
            kwargs = {"revision": self.config["revision"], "local_files_only": True}
            self.extractor = AutoFeatureExtractor.from_pretrained(self.config["id"], **kwargs)
            tokenizer = AutoTokenizer.from_pretrained(self.config["id"], **kwargs)
            self.vocab = tokenizer.get_vocab()
            self.model = AutoModelForCTC.from_pretrained(self.config["id"], **kwargs).eval().to(self.device)
            self.blank_id = self.model.config.pad_token_id
        self.profile = json.loads((ROOT / "docs/experiments/results/s01-initial-evidence.json").read_text())["selected_experimental_profile"]
        self.infer(np.zeros(16000, dtype=np.float32))  # Calentar antes de habilitar la página.

    def infer(self, audio):
        inputs = ({"input_values": torch.from_numpy(audio.copy()).unsqueeze(0).to(self.device)}
                  if self.extractor is None else self.extractor(audio, sampling_rate=16000, return_tensors="pt").to(self.device))
        with torch.inference_mode():
            return self.model(**inputs).logits[0].float().cpu().numpy()

    def analyze(self, audio, text):
        started = time.perf_counter()
        expected = reference(text)
        duration = len(audio) / 16000
        rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
        result = {"reference": expected, "duration_seconds": duration, "rms": rms,
                  "model": self.config["id"], "model_key": self.key, "label": self.config["label"],
                  "revision": self.config["revision"], "license": self.config["license"], "units": [],
                  "calibration_version": self.profile["calibration_version"] if self.key == "w2v2-base" else None}
        if rms < .001:
            return {**result, "observed_ipa": "", "notice": "La señal es muy baja. Acércate al micrófono y vuelve a grabar.",
                    "elapsed_seconds": time.perf_counter() - started}
        logits = self.infer(audio)
        # Decodificación acústica libre: NO se genera a partir del texto esperado.
        symbols = ctc_symbols(logits, self.vocab, self.blank_id)
        result["observed_ipa"] = " ".join(symbols)
        result["observed_symbols"] = symbols
        if expected["phones"] is None:
            result["notice"] = "La referencia contiene sonidos aún no mapeados. Se muestra la IPA libre, sin comparación por unidad."
        else:
            result["reference_comparison"] = compare_reference(expected["phones"], symbols)
            try:
                if self.key == "xeus":
                    units, _, _, _ = score_xeus(logits, self.vocab, expected["phones"], duration)
                else:
                    units, _, _ = score_phones(group_log_probs(logits, self.vocab), expected["phones"], duration)
                for i, row in enumerate(units):
                    threshold = self.profile["thresholds"].get(row["expected"]) if self.key == "w2v2-base" else None
                    row.update(unit=i, expected_ipa=expected["unit_ipa"][i],
                               observed_ipa="—" if self.key == "xeus" else PHONE_IPA.get(row["observed"], ["?" if row["observed"] == "<other>" else "∅"])[0], threshold=threshold,
                               status="uncalibrated" if threshold is None else
                               "review" if row["posterior_score"] >= threshold else "no_flag")
                result["units"] = units
            except ValueError:
                result["notice"] = "No se logró alinear esta grabación. La IPA libre sigue disponible; prueba otra vez."
        result["elapsed_seconds"] = time.perf_counter() - started
        return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Sin texto de frases ni audio en logs.
        print(f"[demo] {self.command} {urlsplit(self.path).path}", flush=True)

    def send(self, code, body, content_type="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        allowed = {f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in allowed and (origin is None or origin in {f"http://{h}" for h in allowed})

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {"error": "Usa la página desde localhost."})
        path = urlsplit(self.path).path
        if path == "/api/config":
            anchors = json.loads((ROOT / "docs/experiments/results/s01-g2p-transfer-evidence.json").read_text())["draft_anchors"]
            return self.send(200, {"phrases": [{"id": a["id"], "text": a["text"]} for a in anchors],
                                   "models": [{"key": k, **e.config} for k, e in self.server.engines.items()],
                                   "default_model": next(iter(self.server.engines)),
                                   "device": str(self.server.engine.device), "max_seconds": MAX_SECONDS})
        files = {"/": ("index.html", "text/html; charset=utf-8"),
                 "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                 "/style.css": ("style.css", "text/css; charset=utf-8")}
        if path not in files:
            return self.send(404, {"error": "Ruta no encontrada."})
        name, mime = files[path]
        self.send(200, (HERE / "web" / name).read_bytes(), mime)

    def do_POST(self):
        if not self.allowed():
            return self.send(403, {"error": "Usa la página desde localhost."})
        path = urlsplit(self.path).path
        if path not in {"/api/reference", "/api/analyze", "/api/compare"}:
            return self.send(404, {"error": "Ruta no encontrada."})
        acquired = False
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self.send(413, {"error": "Solicitud vacía o demasiado grande."})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.send(415, {"error": "Se requiere JSON."})
            self.connection.settimeout(15)
            payload = json.loads(self.rfile.read(length))
            text = checked_text(payload.get("text"))
            if path == "/api/reference":
                return self.send(200, reference(text))
            acquired = self.server.inference_lock.acquire(blocking=False)
            if not acquired:
                return self.send(429, {"error": "El modelo está analizando otra grabación. Intenta en unos segundos."})
            encoded = payload.get("audio_base64")
            if not isinstance(encoded, str):
                raise ValueError("Falta la grabación.")
            audio = decode_audio(base64.b64decode(encoded, validate=True))
            if path == "/api/compare":
                results = []
                audio_hash = hashlib.sha256(audio.astype("<f4").tobytes()).hexdigest()
                for key, engine in self.server.engines.items():
                    try:
                        results.append({**engine.analyze(audio, text), "audio_sha256_pcm16k": audio_hash})
                    except Exception:
                        results.append({"model_key": key, "label": engine.config["label"], "error": "Este modelo no pudo procesar el audio."})
                self.send(200, {"results": results, "same_audio": True, "audio_sha256_pcm16k": audio_hash})
            else:
                key = payload.get("model", next(iter(self.server.engines)))
                if key not in self.server.engines:
                    raise ValueError("Modelo no cargado")
                self.send(200, self.server.engines[key].analyze(audio, text))
        except (ValueError, TypeError, AttributeError, subprocess.TimeoutExpired):
            self.send(400, {"error": "Texto o audio no válidos. Usa una frase de hasta 180 caracteres y un audio de 0,25 a 20 segundos."})
        except Exception:
            self.send(500, {"error": "El modelo no pudo procesar el audio. Intenta otra vez."})
        finally:
            if acquired:
                self.server.inference_lock.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="cuda:1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--models", nargs="+", choices=DEMO_MODELS, default=["xeus", "koel", "w2v2-base"])
    args = parser.parse_args()
    engines = {}
    for key in dict.fromkeys(args.models):
        print(f"Cargando {DEMO_MODELS[key]['id']} en {args.device}…", flush=True)
        engines[key] = Engine(args.device, key)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.engines = engines
    server.engine = next(iter(engines.values()))
    server.inference_lock = threading.Lock()
    print(f"Listo: http://localhost:{args.port} — audio solo en memoria, sin historial.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
