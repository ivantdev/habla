"""Recorrido real del MVP sin navegador (D-21): API en modo real dentro del proceso + llama-server + servicio de voz.

Los turnos del estudiante se sintetizan con Libra-TTS (`/tts` del servicio de voz) a partir de frases con errores
y se envían por el WebSocket en frames de 20 ms a ritmo de micrófono. El reloj de la práctica se adelanta para no
esperar la duración elegida. Mide el tiempo desde `student.turn_ended` hasta `tutor.audio_started`.

Requiere `servicios/servidores.sh` en marcha. Desde la raíz del repositorio:
  PYTHONPATH=. ~/modelos-habla/venv-voz/bin/python servicios/recorrido.py              # recorrido completo
  PYTHONPATH=. ~/modelos-habla/venv-voz/bin/python servicios/recorrido.py --latencia 4 # solo latencia, 4 rondas
"""
import argparse
import json
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import numpy as np
from fastapi.testclient import TestClient

from habla.app import API, create_app
from habla.channel import HEADER, ZERO_UUID
from habla.config import Settings
from habla.fixtures import CATALOG
from habla.orchestration import Clock

ORIGIN = "http://127.0.0.1:3000"
VOZ = "http://127.0.0.1:8090"
FRASES = [
    "Hi! My name is Nico and I study software engineering.",  # responde a la presentación del tutor
    "Yesterday he go to the market and buy many apple.",
    "She don't like vegetables because they is bitter.",
    "I have twenty years and I am agree with you.",
    "He do homework every day after the school.",
    "I usually walk to work when the weather is nice.",
]
# Repeticiones de la corrección: acierta el primer tema, falla dos veces el segundo y acierta el resto.
PLAN = ["right", "wrong", "wrong", "right", "right", "right"]


class FastClock(Clock):
    """Reloj real que se puede adelantar para vencer el plazo de la conversación."""

    def __init__(self):
        self.offset = 0.0
        self.epoch = datetime.now(timezone.utc)
        self.t0 = time.monotonic()

    def wall(self):
        return self.epoch + timedelta(seconds=time.monotonic() - self.t0 + self.offset)

    def monotonic(self):
        return time.monotonic() + self.offset


def say(text: str) -> bytes:
    """PCM s16le a 16 kHz con la voz de Libra-TTS."""
    r = httpx.post(f"{VOZ}/tts", json={"text": text, "slow": False, "rate": 16000}, timeout=60)
    r.raise_for_status()
    return r.content


class Stream:
    def __init__(self, socket, pid):
        self.socket, self.pid, self.sid, self.seq = socket, pid, None, 0
        self.log = []

    def send(self, kind, payload):
        self.seq += 1
        self.socket.send_json({"v": 1, "event_id": str(uuid4()), "practice_id": self.pid, "stream_id": self.sid,
                               "seq": self.seq, "occurred_at": datetime.now(timezone.utc).isoformat(),
                               "type": kind, "payload": payload})

    def get(self, *kinds):
        while True:
            m = self.socket.receive()
            if "text" in m:
                e = json.loads(m["text"])
                self.log.append((time.monotonic(), e["type"], e["payload"]))
                if e["type"] == "practice.error":
                    print("  !! error", e["payload"])
                if e["type"] in kinds:
                    return e

    def turn(self, pcm: bytes) -> float:
        """Envía un turno a ritmo de micrófono y devuelve el instante en que se marcó su fin."""
        tid = uuid4()
        self.send("student.speech_started", {"turn_id": str(tid), "client_offset_ms": 0})
        frames = [pcm[i:i + 640].ljust(640, b"\0") for i in range(0, len(pcm), 640)]
        for n, f in enumerate(frames):
            self.socket.send_bytes(HEADER.pack(1, 1, 0, n, UUID(self.sid).bytes, tid.bytes, ZERO_UUID) + f)
            time.sleep(0.02)
        self.send("student.turn_ended", {"turn_id": str(tid), "last_chunk_seq": len(frames) - 1})
        return time.monotonic()

    def tutor_said(self):
        return [p for _, k, p in self.log if k == "transcript.updated" and p["speaker"] == "tutor"][-1]["text"]


def conversation(st: Stream, turns: list[bytes]) -> list[float]:
    latencies = []
    for pcm in turns:
        ended = st.turn(pcm)
        st.get("tutor.audio_started")
        latencies.append((time.monotonic() - ended) * 1000)
        st.get("tutor.audio_ended")
    return latencies


def correction(s, st: Stream, clock: FastClock, pid: str):
    t = time.monotonic()
    clock.offset += 300
    s.get(f"practices/{pid}")
    st.get("practice.state_changed")
    print(f"despedida: {st.tutor_said()}")
    state = st.get("correction.updated")["payload"]
    print(f"temas listos {(time.monotonic() - t):.1f} s después del cierre:")
    for topic in state["topics"]:
        print(f"  [{topic['category']}] «{topic['student_quote']}» → «{topic['correction_en']}»")
    if state["topics"]:
        state = st.get("correction.updated")["payload"]
        st.get("tutor.audio_ended")
    plan = list(PLAN)
    while state["active"] is not None:
        topic = state["topics"][state["active"]]
        action = plan.pop(0)
        st.turn(say(topic["correction_en"] if action == "right" else topic["student_quote"]))
        state = st.get("correction.updated")["payload"]
        done = next(x for x in state["topics"] if x["id"] == topic["id"])
        print(f"  intento ({action}) «{done['last_attempt']}»: {done['status']} pista={done['hint_en']}")
        st.get("tutor.audio_ended")
        print(f"     tutor: {st.tutor_said()}")
    st.get("report.ready")
    report = s.get(f"practices/{pid}/report").json()
    print("informe:", json.dumps(report["categories"], ensure_ascii=False)[:600])


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--latencia", type=int, default=0, metavar="RONDAS",
                   help="solo conversación: repite las 5 frases RONDAS veces e informa p50/p95")
    args = p.parse_args()
    turns = [say(f) for f in FRASES]
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder), turns, args.latencia)


def run(data: Path, turns: list[bytes], rounds: int):
    clock = FastClock()
    app = create_app(Settings(data, mode="real", model_seconds=60), clock)
    with TestClient(app, base_url=ORIGIN + API, headers={"Origin": ORIGIN}) as s:
        print("health", s.get("health").json())
        view = s.post("practices", json={"level": "B1", "topic_id": "restaurant", "duration_seconds": 300,
                                         "catalog_version": CATALOG.version}).json()
        with s.websocket_connect(f"ws://127.0.0.1:3000{API}/practices/{view['id']}/stream") as ws:
            st = Stream(ws, view["id"])
            st.send("stream.open", {"audio_profile_id": "pcm16-v1", "client_instance_id": str(uuid4())})
            st.sid = st.get("stream.ready")["payload"]["stream_id"]
            t = time.monotonic()
            s.post(f"practices/{view['id']}/start", json={"state_version": 1})
            st.get("tutor.audio_started")
            print(f"apertura: primer audio en {(time.monotonic() - t) * 1000:.0f} ms")
            st.get("tutor.audio_ended")
            ends = st.get("practice.state_changed")["payload"]["conversation_ends_at"]
            print(f"apertura: {st.tutor_said()}\nel reloj arranca tras la apertura: termina {ends}")
            lat = np.array(conversation(st, turns * rounds if rounds else turns[:5]))
            print("latencia", json.dumps({"n": len(lat), "p50": round(float(np.percentile(lat, 50))),
                                          "p95": round(float(np.percentile(lat, 95))), "min": round(float(lat.min())),
                                          "max": round(float(lat.max())), "ms": [round(x) for x in lat]}))
            partials = [p for _, k, p in st.log if k == "phonetics.partial"]
            words = [p for _, k, p in st.log if k == "phonetics.turn"]
            print(f"fonética: {len(partials)} parciales y {len(words)} por turno")
            tutor = [p["text"] for _, k, p in st.log if k == "transcript.updated" and p["speaker"] == "tutor"
                     and p["status"] == "final"]
            print(f"respuesta a la presentación: {tutor[1] if len(tutor) > 1 else None}")
            if not rounds:
                correction(s, st, clock, view["id"])
                print("audio restante tras el informe:", list((data / "audio").iterdir()))


if __name__ == "__main__":
    main()
