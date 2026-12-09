import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import logging
import time
from uuid import UUID, uuid4
import wave

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from starlette.websockets import WebSocketDisconnect

from habla.app import API, create_app
from habla.audio import AudioStore, INPUT_RATE, wav_bytes
from habla.channel import AUDIO_PROFILE, HEADER, MAX_FRAME_BYTES, ZERO_UUID
from habla.config import Settings
from habla.contracts import AudioAsset, ConsentRecord, Practice, Status, utc_now
from habla.fixtures import CATALOG, FIXTURE_PATH, REFERENCES, fixture_text, tone
from habla.identity import BASE_CONSENT_ID, seed_base_user
from habla.orchestration import Clock
from habla.schema import SCHEMA_PATH, schema_text
from habla.correction import FALLBACK, INTRO
from habla.errors import PlatformError
from habla.simulators import Simulators
from habla.storage import PracticeStore, connect


ORIGIN = "http://127.0.0.1:3000"
SAMPLE = wav_bytes(tone(INPUT_RATE, 420, 320), INPUT_RATE)


class TestClock(Clock):
    __test__ = False

    def __init__(self):
        self.value = 0.0
        self.epoch = datetime(2026, 10, 30, tzinfo=timezone.utc)

    def wall(self):
        return self.epoch + timedelta(seconds=self.value)

    def monotonic(self):
        return self.value


@contextmanager
def client(settings, clock=None):
    with TestClient(create_app(settings, clock), base_url=ORIGIN + API, headers={"Origin": ORIGIN}) as session:
        yield session


def select(duration=300):
    return {"level": "A2", "topic_id": "restaurant", "duration_seconds": duration, "catalog_version": CATALOG.version}


def create(session, duration=300):
    response = session.post("practices", json=select(duration))
    assert response.status_code == 201, response.text
    return response.json()


def practice(session, practice_id):
    response = session.get(f"practices/{practice_id}")
    assert response.status_code == 200, response.text
    return response.json()


def wait_for(session, practice_id, status):
    deadline = time.monotonic() + 4
    while True:
        view = practice(session, practice_id)
        if view["status"] == status:
            return view
        assert time.monotonic() < deadline, view
        time.sleep(0.015)


class TestStream:
    __test__ = False

    def __init__(self, socket, practice_id):
        self.socket = socket
        self.practice_id = practice_id
        self.stream_id = None
        self.seq = 0

    def send(self, event, payload):
        self.seq += 1
        self.socket.send_json({
            "v": 1, "event_id": str(uuid4()), "practice_id": self.practice_id, "stream_id": self.stream_id,
            "seq": self.seq, "occurred_at": utc_now().isoformat(), "type": event, "payload": payload,
        })

    def get(self, kind):
        while True:
            received = self.socket.receive()
            assert received["type"] == "websocket.send", received
            if "text" in received:
                event = json.loads(received["text"])
                if event["type"] == kind:
                    return event

    def open(self, profile=AUDIO_PROFILE):
        self.send("stream.open", {"audio_profile_id": profile, "client_instance_id": str(uuid4())})

    def turn(self, *, end=True, acknowledge=None, frames=3):
        turn = uuid4()
        self.send("student.speech_started", {
            "turn_id": str(turn), "client_offset_ms": 0, "interrupted_generation_id": acknowledge, "heard_until_ms": 20,
        })
        pcm = SAMPLE[44:44 + 640]
        order = (0, 0, 2, 1) if frames == 3 else range(frames)  # duplicados, hueco y paquete fuera de orden
        for sequence in order:
            self.socket.send_bytes(
                HEADER.pack(1, 1, 0, sequence, UUID(self.stream_id).bytes, turn.bytes, ZERO_UUID) + pcm,
            )
        if end:
            self.send("student.turn_ended", {"turn_id": str(turn), "last_chunk_seq": frames - 1})
        return str(turn)


@contextmanager
def started(session, duration=300, opening=True):
    view = create(session, duration)
    path = f"practices/{view['id']}"
    with session.websocket_connect(f"ws://127.0.0.1:3000{API}/{path}/stream") as socket:
        stream = TestStream(socket, view["id"])
        stream.open()
        ready = stream.get("stream.ready")
        stream.stream_id = ready["stream_id"]
        assert ready["payload"]["max_frame_bytes"] == MAX_FRAME_BYTES == 56 + 960
        response = session.post(f"{path}/start", json={"state_version": 1})
        assert response.status_code == 200, response.text
        assert stream.get("practice.state_changed")["payload"]["status"] == "conversation"
        view = response.json()
        assert view["conversation_ends_at"] is None  # el reloj espera a la presentación del tutor
        if opening:  # el tutor se presenta, pregunta y entonces arranca el reloj
            stream.get("tutor.audio_ended")
            changed = stream.get("practice.state_changed")["payload"]
            assert changed["status"] == "conversation" and changed["conversation_ends_at"]
            view = practice(session, view["id"])
        yield view, stream


def to_correction(session, clock, view, stream):
    """Vence el reloj, espera la despedida del tutor y la presentación del primer tema."""
    clock.value += view["duration_seconds"]
    assert practice(session, view["id"])["status"] == "conversation"  # el tutor se despide antes del cambio
    assert stream.get("practice.state_changed")["payload"]["status"] == "correction"
    state = stream.get("correction.updated")["payload"]
    assert state["ready"] and state["active"] is None
    if state["topics"]:
        state = stream.get("correction.updated")["payload"]
        stream.get("tutor.audio_ended")
    return practice(session, view["id"]), state


def repeat(stream):
    """Una repetición del estudiante en la corrección; devuelve el estado nuevo del tema."""
    stream.turn()
    state = stream.get("correction.updated")["payload"]
    stream.get("tutor.audio_ended")
    return state


def finish(session, clock, view, stream):
    """Recorrido completo con el simulador: un tema que se falla dos veces y queda para repasar."""
    stream.turn()
    assert stream.get("transcript.updated")["payload"]["speaker"] == "student"
    stream.get("tutor.audio_ended")
    view, state = to_correction(session, clock, view, stream)
    assert [topic["status"] for topic in state["topics"]] == ["active"]
    assert repeat(stream)["topics"][0]["attempts"] == 1
    final = repeat(stream)
    assert final["active"] is None and final["topics"][0]["status"] == "review"
    return final


def test_schema_and_fixtures_match_and_reject_unknown_state():
    assert SCHEMA_PATH.read_text(encoding="utf-8") == schema_text()
    assert FIXTURE_PATH.read_text(encoding="utf-8") == fixture_text()
    examples = json.loads(fixture_text())
    ConsentRecord.model_validate_json(json.dumps(examples["consent"]))
    for raw in examples["audio_assets"]:
        AudioAsset.model_validate_json(json.dumps(raw))
    for raw in examples["practices"]:
        Practice.model_validate_json(json.dumps(raw))
    with pytest.raises(ValidationError):
        Practice.model_validate_json(json.dumps({**raw, "status": "unknown"}))


def test_configuration_and_origin_before_recording(tmp_path, monkeypatch):
    monkeypatch.setenv("HABLA_CORPUS_ENABLED", "1")
    monkeypatch.delenv("HABLA_CORPUS_MEMBER", raising=False)
    with pytest.raises(RuntimeError, match="HABLA_CORPUS_MEMBER"):
        with TestClient(create_app()):
            pass
    with client(Settings(tmp_path)) as session:
        assert session.get("health").json()["simulation"] is True
        assert session.get("dev/fixtures").json() == session.get("dev/fixtures").json()
        assert session.get("catalog", headers={"Origin": "http://other.invalid"}).status_code == 403
        assert session.post("practices", json={**select(), "owner_id": "otro"}).status_code == 422
        assert session.post("practices", json={**select(), "consent_id": "otro"}).status_code == 409
        view = create(session)
        path = f"ws://127.0.0.1:3000{API}/practices/{view['id']}/stream"
        with pytest.raises(WebSocketDisconnect):
            with session.websocket_connect(path, headers={"Origin": "http://other.invalid"}):
                pass
        with session.websocket_connect(path) as socket:
            stream = TestStream(socket, view["id"])
            stream.open("incompatible")
            assert stream.get("stream.rejected")["payload"]["code"] == "UNSUPPORTED_AUDIO_PROFILE"
        assert session.post(f"practices/{view['id']}/start", json={"state_version": 1}).status_code == 409
        assert list((tmp_path / "audio").iterdir()) == []


def test_public_origin_for_tunnel(tmp_path, monkeypatch):
    public = "https://demo-habla.trycloudflare.com"
    for invalid in ("http://demo.example.com", "https://demo.example.com/", "https://demo.example.com:8443", "*"):
        monkeypatch.setenv("HABLA_PUBLIC_ORIGIN", invalid)
        with pytest.raises(RuntimeError, match="HABLA_PUBLIC_ORIGIN"):
            Settings.from_env()
    monkeypatch.setenv("HABLA_PUBLIC_ORIGIN", public)
    assert Settings.from_env().public_origin == public
    with client(Settings(tmp_path)) as session:
        assert session.get(f"{public}{API}/catalog", headers={"Origin": public}).status_code == 400
    with client(Settings(tmp_path, public_origin=public)) as session:
        assert session.get("catalog").status_code == 200
        assert session.get(f"{public}{API}/catalog", headers={"Origin": public}).status_code == 200
        assert session.get(f"{public}{API}/catalog", headers={"Origin": "https://otro.trycloudflare.com"}).status_code == 403
        assert session.get(f"https://otro.trycloudflare.com{API}/catalog", headers={"Origin": public}).status_code == 400
        view = session.post(f"{public}{API}/practices", json=select(), headers={"Origin": public}).json()
        path = f"wss://demo-habla.trycloudflare.com{API}/practices/{view['id']}/stream"
        with pytest.raises(WebSocketDisconnect):
            with session.websocket_connect(path, headers={"Origin": "https://otro.trycloudflare.com"}) as socket:
                socket.receive_json()
        with session.websocket_connect(path, headers={"Origin": public}) as socket:
            stream = TestStream(socket, view["id"])
            stream.open()
            stream.get("stream.ready")


def test_atomic_slot_and_history_under_load(tmp_path):
    with client(Settings(tmp_path)) as session:
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: session.post("practices", json=select()), range(2)))
        assert sorted(response.status_code for response in responses) == [201, 409]
        view = next(response.json() for response in responses if response.status_code == 201)
        with session.websocket_connect(f"ws://127.0.0.1:3000{API}/practices/{view['id']}/stream") as socket:
            stream = TestStream(socket, view["id"])
            stream.open()
            stream.get("stream.ready")
            busy = session.post("practices", json=select())
            assert busy.json()["error"]["code"] == "SERVER_BUSY"
            assert session.get("history").json()["items"][0]["id"] == view["id"]
        assert wait_for(session, view["id"], "incomplete")["reason_code"] == "CHANNEL_CLOSED"
        create(session)


@pytest.mark.parametrize("duration", [60, 300, 600])
def test_clock_and_stale_commands(tmp_path, duration):
    clock = TestClock()
    with client(Settings(tmp_path), clock) as session, started(session, duration) as (view, stream):
        assert view["conversation_ends_at"] == (clock.epoch + timedelta(seconds=duration)).isoformat().replace("+00:00", "Z")
        stale = session.post(f"practices/{view['id']}/start", json={"state_version": 1})
        assert stale.json()["error"]["code"] == "STATE_CONFLICT"
        clock.value = duration - 0.001
        assert practice(session, view["id"])["status"] == "conversation"
        clock.value = duration
        assert practice(session, view["id"])["status"] == "conversation"  # el tutor se despide
        farewell = stream.get("transcript.updated")["payload"]
        assert farewell["speaker"] == "tutor" and "correction" in farewell["text"]
        assert stream.get("practice.state_changed")["payload"]["status"] == "correction"
        assert stream.get("correction.updated")["payload"] == {"ready": True, "active": None, "topics": []}
        assert stream.get("report.ready")  # sin turnos del estudiante no hay temas que corregir
        result = wait_for(session, view["id"], "completed")
        report = session.get(f"practices/{view['id']}/report").json()
        assert report["categories"]["grammar"]["status"] == "not_evaluated"
        assert report["id"] == result["report_id"] and not list((tmp_path / "audio").iterdir())


def test_report_audio_history_and_comparison(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.habla")
    clock = TestClock()
    completed = []
    with client(Settings(tmp_path), clock) as session:
        for _ in range(2):
            with started(session) as (view, stream):
                final = finish(session, clock, view, stream)
                topic = final["topics"][0]
                assert topic["student_quote"] == "I like this place" and topic["hint_en"]
                assert topic["phonetics"]["expected"]
                event = stream.get("report.ready")
                check = wait_for(session, view["id"], "completed")
                assert event["payload"]["report_id"] == check["report_id"]
                assert not list((tmp_path / "audio").iterdir())
                report = session.get(f"practices/{view['id']}/report")
                assert report.status_code == 200
                assert report.headers["cache-control"] == "no-store"
                assert report.json()["id"] == check["report_id"]
                vocabulary = report.json()["categories"]["vocabulary"]["observations"]
                assert [(item["student_quote"], item["correction_en"], item["repetition"]) for item in vocabulary] == [
                    ("I like this place", "I really like this place", "review"),
                ]
                assert report.json()["categories"]["pronunciation"]["status"] == "not_evaluated"
                completed.append(view["id"])
        page = session.get("history", params={"limit": 1}).json()
        assert [item["id"] for item in page["items"]] == [completed[1]]
        assert page["items"][0]["audio_availability"] == "unavailable"
        page = session.get("history", params={"limit": 1, "cursor": page["next_cursor"]}).json()
        assert [item["id"] for item in page["items"]] == [completed[0]]
        assert page["next_cursor"] is None
        comparison = session.get("comparisons", params=dict(zip(("left", "right"), completed))).json()
        assert comparison["compatible"] and comparison["sounds"] == []
        assert session.get("comparisons", params={"left": completed[0], "right": completed[0]}).status_code == 409
    assert "metric=tutor_first_frame_queued" in caplog.text and "metric=report_ready" in caplog.text


def test_correct_repetition_advances_and_contractions_reach_the_model(tmp_path, monkeypatch):
    checked = []

    async def contraction(self, expected, said):
        checked.append((expected, said))
        return True, None

    monkeypatch.setattr(Simulators, "check_repetition", contraction)
    clock = TestClock()
    with client(Settings(tmp_path), clock) as session, started(session) as (view, stream):
        stream.turn()
        stream.get("tutor.audio_ended")
        view, state = to_correction(session, clock, view, stream)
        final = repeat(stream)
        assert final["active"] is None and final["topics"][0]["status"] == "achieved"
        assert final["topics"][0]["attempts"] == 1
        assert checked == [("I really like this place", "I like this place.")]
        wait_for(session, view["id"], "completed")
        report = session.get(f"practices/{view['id']}/report").json()
        assert report["categories"]["vocabulary"]["observations"][0]["repetition"] == "achieved"


def test_no_live_phonetics_during_the_turn(tmp_path, monkeypatch):
    calls = []

    async def partial(self, pcm):
        calls.append(len(pcm))
        return "partial"

    monkeypatch.setattr(Simulators, "phonetics_partial", partial)
    with client(Settings(tmp_path), TestClock()) as session, started(session) as (view, stream):
        stream.turn(frames=120)  # 2,4 s de voz
        stream.get("tutor.audio_started")
        words = stream.get("phonetics.turn")["payload"]["words"]
        assert calls == []
        assert [row["word"] for row in words] == ["I", "like", "this", "place."]


def test_conversation_and_native_ipa_survive_publication_and_restart(tmp_path, monkeypatch):
    original = Simulators.phonetics_words
    reference_segments = [
        {"text": "hɑː", "differs": False, "extra_heard": None},
        {"text": "", "differs": True, "extra_heard": "ɹ"},
        {"text": "d", "differs": False, "extra_heard": None},
    ]

    async def delayed(self, pcm, words):
        await asyncio.sleep(.5)
        return [{**row, "heard": "hɑːɹd", "expected": "hɑːd", "differences": 1,
                 "comparison_status": "difference", "reference_segments": reference_segments}
                for row in await original(self, pcm, words)]

    monkeypatch.setattr(Simulators, "phonetics_words", delayed)
    settings = Settings(tmp_path)
    with client(settings, TestClock()) as session, started(session) as (view, stream):
        path = f"practices/{view['id']}"
        stream.turn()
        student = stream.get("transcript.updated")["payload"]
        assert student["speaker"] == "student"
        assert session.post(f"{path}/finish", json={"state_version": view["state_version"]}).status_code == 202
        wait_for(session, view["id"], "completed")
        saved = session.get(f"{path}/conversation").json()
        turns = saved["items"]
        assert [t["sequence"] for t in turns] == sorted(t["sequence"] for t in turns)
        spoken = [t for t in turns if t["speaker"] == "student"]
        assert len(spoken) == 1 and spoken[0]["text"] == student["text"]
        assert spoken[0]["phonetics"][0]["heard"] == "hɑːɹd"  # el historial conserva la IPA nativa
        assert spoken[0]["phonetics"][0]["expected"] == "hɑːd"
        assert spoken[0]["phonetics"][0]["reference_segments"] == reference_segments
        assert not list((tmp_path / "audio").iterdir())
        assert session.get("practices/missing/conversation").status_code == 404
    with client(settings) as session:
        assert session.get(f"{path}/conversation").json() == saved


def test_older_conversations_without_stored_ipa_still_open(tmp_path):
    with client(Settings(tmp_path), TestClock()) as session, started(session) as (view, stream):
        stream.turn()
        stream.get("tutor.audio_ended")
        path = f"practices/{view['id']}"
        session.post(f"{path}/cancel", json={"state_version": view["state_version"]})
        with connect(tmp_path) as db, db:
            for row in db.execute("SELECT id, data FROM simulated_turns WHERE practice_id = ?", (view["id"],)).fetchall():
                payload = json.loads(row["data"])
                payload.pop("phonetics", None)
                db.execute("UPDATE simulated_turns SET data = ? WHERE practice_id = ? AND id = ?",
                           (json.dumps(payload), view["id"], row["id"]))
        response = session.get(f"{path}/conversation")
        assert response.status_code == 200
        assert any(t["speaker"] == "student" for t in response.json()["items"])
        assert all(t["phonetics"] is None for t in response.json()["items"])


def test_resuming_keeps_both_ipa_results_without_replacing_the_latest(tmp_path, monkeypatch):
    original_words, original_tutor = Simulators.phonetics_words, Simulators.tutor
    calls = 0

    async def phonetics(self, pcm, words):
        nonlocal calls
        calls += 1
        first = calls == 1
        if first:
            await asyncio.sleep(.5)
        return [{**row, "heard": "hɑːɹd" if first else "tʃuːz"} for row in await original_words(self, pcm, words)]

    async def tutor(self, practice, catalog, turns, phase, retry):
        await asyncio.sleep(1)
        async for sentence in original_tutor(self, practice, catalog, turns, phase, retry):
            yield sentence

    monkeypatch.setattr(Simulators, "phonetics_words", phonetics)
    monkeypatch.setattr(Simulators, "tutor", tutor)
    with client(Settings(tmp_path), TestClock()) as session, started(session) as (view, stream):
        first = stream.turn()
        stream.get("transcript.updated")
        second = stream.turn()
        assert stream.get("phonetics.turn")["payload"]["turn_id"] == second
        while True:
            received = stream.socket.receive()
            if "text" not in received:
                continue
            event = json.loads(received["text"])
            assert event["type"] != "phonetics.turn"  # el primer turno termina tarde y solo se guarda
            if event["type"] == "tutor.audio_ended":
                break
        turns = session.get(f"practices/{view['id']}/conversation").json()["items"]
        stored = {t["id"]: t["phonetics"] for t in turns if t["speaker"] == "student"}
        assert stored[first][0]["heard"] == "hɑːɹd"
        assert stored[second][0]["heard"] == "tʃuːz"


def spoken_until_silence(stream):
    """Textos del tutor hasta que termina su audio."""
    texts = []
    while True:
        received = stream.socket.receive()
        if "text" not in received:
            continue
        event = json.loads(received["text"])
        if event["type"] == "transcript.updated" and event["payload"]["speaker"] == "tutor":
            texts.append(event["payload"]["text"])
        if event["type"] in ("tutor.audio_ended", "practice.error"):
            return texts


def test_empty_tutor_reply_still_releases_the_microphone(tmp_path, monkeypatch):
    original = Simulators.tutor

    async def silent(self, practice, catalog, turns, phase, retry):
        if phase == "conversation":
            return
        async for sentence in original(self, practice, catalog, turns, phase, retry):
            yield sentence

    monkeypatch.setattr(Simulators, "tutor", silent)
    with client(Settings(tmp_path), TestClock()) as session, started(session) as (view, stream):
        stream.turn()
        stream.get("tutor.audio_started")
        assert spoken_until_silence(stream)[-1] == FALLBACK["conversation"]


def test_correction_retry_repeats_the_whole_introduction(tmp_path, monkeypatch):
    original, failed = Simulators.tts, []

    async def flaky(self, text, retry, slow=False):
        if slow and not retry and not failed:  # falla la frase modelo, después de empezar a sonar
            failed.append(text)
            raise PlatformError(503, "TTS_UNAVAILABLE", "Falló una operación simulada.", retryable=True)
        return await original(self, text, retry, slow)

    monkeypatch.setattr(Simulators, "tts", flaky)
    clock = TestClock()
    with client(Settings(tmp_path), clock) as session, started(session) as (view, stream):
        stream.turn()
        stream.get("tutor.audio_ended")
        clock.value += view["duration_seconds"]
        practice(session, view["id"])
        assert stream.get("practice.state_changed")["payload"]["status"] == "correction"
        error = stream.get("practice.error")["payload"]
        failed_view = wait_for(session, view["id"], "recoverable_error")
        assert session.post(f"practices/{view['id']}/retry", json={
            "state_version": failed_view["state_version"], "operation_id": error["operation_id"],
        }).status_code == 202
        stream.get("tutor.audio_started")
        said = spoken_until_silence(stream)[-1]
        assert "Repeat with me" in said and failed[0] in said
        assert repeat(stream)["topics"][0]["attempts"] == 1


def test_tutor_introduces_itself_before_the_clock_starts(tmp_path):
    with client(Settings(tmp_path), TestClock()) as session, started(session, opening=False) as (view, stream):
        assert view["conversation_ends_at"] is None
        opening = spoken_until_silence(stream)[-1]
        assert opening == " ".join(INTRO) and opening.endswith("what's your name? Tell me a little about yourself.")
        changed = stream.get("practice.state_changed")["payload"]
        assert changed["conversation_ends_at"] == "2026-10-30T00:05:00Z"  # 300 s desde que terminó


def speakers_until_silence(stream):
    """Quién habló (un turno por id) hasta que termina el audio del tutor."""
    order = {}
    while True:
        received = stream.socket.receive()
        if "text" not in received:
            continue
        event = json.loads(received["text"])
        if event["type"] == "transcript.updated":
            order.setdefault(event["payload"]["id"], event["payload"]["speaker"])
        if event["type"] in ("tutor.audio_ended", "practice.error"):
            return list(order.values())


def test_student_resumes_before_transcription_and_both_parts_join(tmp_path, monkeypatch):
    original, heard = Simulators.asr, []

    async def slow(self, pcm, retry):
        heard.append(len(pcm))
        if len(heard) == 1:
            await asyncio.sleep(2)  # la primera transcripción no llega antes de que retome la palabra
        return await original(self, pcm, retry)

    monkeypatch.setattr(Simulators, "asr", slow)
    with client(Settings(tmp_path), TestClock()) as session, started(session) as (view, stream):
        stream.turn()  # graba 2 frames: el duplicado y el que llega tarde se descartan
        time.sleep(0.2)
        stream.turn()
        assert speakers_until_silence(stream) == ["student", "tutor"]
        assert heard == [2 * 640, 4 * 640]  # la continuación se transcribe junto con lo anterior


def test_student_resumes_while_the_tutor_thinks(tmp_path, monkeypatch):
    original, calls = Simulators.tutor, []

    async def thinking(self, practice, catalog, turns, phase, retry):
        calls.append(phase)
        if phase == "conversation" and calls.count("conversation") == 1:
            await asyncio.sleep(2)
        async for sentence in original(self, practice, catalog, turns, phase, retry):
            yield sentence

    monkeypatch.setattr(Simulators, "tutor", thinking)
    with client(Settings(tmp_path), TestClock()) as session, started(session) as (view, stream):
        stream.turn()
        time.sleep(0.2)
        stream.turn()
        assert speakers_until_silence(stream) == ["student", "student", "tutor"]
        assert calls.count("conversation") == 2  # la primera respuesta se descartó


def test_time_up_lets_the_student_finish_before_the_farewell(tmp_path):
    clock = TestClock()
    with client(Settings(tmp_path), clock) as session, started(session) as (view, stream):
        speaking = stream.turn(end=False)  # el estudiante sigue hablando cuando vence el plazo
        time.sleep(0.1)
        clock.value += view["duration_seconds"]
        assert practice(session, view["id"])["status"] == "conversation"
        stream.turn(end=False)  # tras el plazo no se abre otro turno
        stream.send("student.turn_ended", {"turn_id": speaking, "last_chunk_seq": 2})
        said = []
        while not said or said[-1][0] != "tutor":
            event = stream.get("transcript.updated")["payload"]
            if event["status"] == "final" or event["speaker"] == "tutor":
                said.append((event["speaker"], event["id"], event["text"]))
        assert said[0][:2] == ("student", speaking)  # su idea se transcribe y cuenta
        assert [speaker for speaker, *_ in said] == ["student", "tutor"]
        stream.get("tutor.audio_ended")
        assert stream.get("practice.state_changed")["payload"]["status"] == "correction"


def test_interruption_records_only_ordered_frames(tmp_path):
    with client(Settings(tmp_path), TestClock()) as session, started(session) as (view, stream):
        stream.turn()
        generation = stream.get("tutor.audio_started")["payload"]["generation_id"]
        stream.turn(acknowledge=generation)
        event = stream.get("tutor.interrupted")
        assert event["payload"]["generation_id"] == generation
        stream.get("tutor.audio_started")
        raw = [asset.read_bytes() for asset in (tmp_path / "audio").glob("*.bin")]
        assert sum(len(data) == 2 * 640 for data in raw) == 2
        operation = session.post(f"practices/{view['id']}/cancel", json={"state_version": view["state_version"]})
        assert operation.status_code == 202
        assert operation.json()["status"] == "succeeded"
        assert wait_for(session, view["id"], "incomplete")["reason_code"] == "CANCELLED"
        assert not list((tmp_path / "audio").iterdir())


@pytest.mark.parametrize("stage", ["asr", "tutor", "tts"])
def test_voice_failure_manual_retry_keeps_deadline(tmp_path, stage):
    config = Settings(tmp_path, mode="demo", scenario=f"{stage}_fail_once")
    with client(config, TestClock()) as session, started(session, opening=stage != "tts") as (view, stream):
        if stage != "tts":
            stream.turn()  # la apertura (presentación fija) no usa ASR ni el LLM
        error = stream.get("practice.error")["payload"]
        assert error["code"] == f"{stage.upper()}_UNAVAILABLE" and error["retryable"]
        failed = wait_for(session, view["id"], "recoverable_error")
        command = {"state_version": failed["state_version"], "operation_id": error["operation_id"]}
        response = session.post(f"practices/{view['id']}/retry", json=command)
        assert response.status_code == 202
        assert response.json()["id"] == error["operation_id"]
        assert session.post(f"practices/{view['id']}/retry", json=command).json()["error"]["code"] == "STATE_CONFLICT"
        stream.get("tutor.audio_ended")
        if stage == "tts":  # falló la apertura: el reloj arranca cuando por fin termina
            assert stream.get("practice.state_changed")["payload"]["conversation_ends_at"]
        resumed = wait_for(session, view["id"], "conversation")
        if stage != "tts":
            assert resumed["conversation_ends_at"] == view["conversation_ends_at"]
        else:
            assert view["conversation_ends_at"] is None and resumed["conversation_ends_at"]


@pytest.mark.parametrize("scenario,outcome", [
    ("commit_fail_once", "completed"),
    ("report_fail_once", "completed"),
    ("report_unavailable", "incomplete"),
    ("file_cleanup_failed", "completed"),
])
def test_report_retry_and_retention(tmp_path, scenario, outcome, monkeypatch):
    clock = TestClock()
    config = Settings(
        tmp_path, mode="demo", scenario=scenario,
        corpus_member="fixture-A" if scenario == "report_unavailable" else None,
    )
    if scenario == "file_cleanup_failed":
        config = Settings(tmp_path)
        original = AudioStore.clean
        failed_once = False

        def locked_file(self, practice_id, retain):
            nonlocal failed_once
            if not failed_once:
                failed_once = True
                raise PermissionError("fixture")
            original(self, practice_id, retain)

        monkeypatch.setattr(AudioStore, "clean", locked_file)
    with client(config, clock) as session, started(session) as (view, stream):
        path = f"practices/{view['id']}"
        stream.turn()
        stream.get("tutor.audio_ended")
        clock.value += view["duration_seconds"]
        if scenario in {"commit_fail_once", "file_cleanup_failed"}:
            view, _ = to_correction(session, clock, view, stream)
            repeat(stream)
            repeat(stream)
        error = stream.get("practice.error")["payload"]
        failed = wait_for(session, view["id"], "recoverable_error")
        assert session.get(f"{path}/report").status_code == 409
        assert session.post(f"{path}/retry", json={
            "state_version": failed["state_version"], "operation_id": error["operation_id"],
        }).status_code == 202
        if scenario == "report_fail_once":
            assert stream.get("correction.updated")["payload"]["topics"][0]["status"] == "pending"
            assert stream.get("correction.updated")["payload"]["active"] == 0
            stream.get("tutor.audio_ended")
            repeat(stream)
            repeat(stream)
        result = wait_for(session, view["id"], outcome)
        assert not list((tmp_path / "audio").iterdir())
        if outcome == "completed":
            assert stream.get("report.ready")["payload"]["report_id"] == result["report_id"]
        else:
            assert result["reason_code"] == "RETRY_EXHAUSTED"
            assert session.get(f"{path}/report").status_code == 409
            archive = tmp_path / "corpus" / view["id"] / "manifest.json"
            manifest = json.loads(archive.read_text(encoding="utf-8"))
            assert manifest["evidence"] == [] and manifest["report"] is None


def test_cancel_during_correction_prevents_late_publish(tmp_path):
    clock = TestClock()
    with client(Settings(tmp_path), clock) as session, started(session) as (view, stream):
        stream.turn()
        stream.get("tutor.audio_ended")
        view, _ = to_correction(session, clock, view, stream)
        assert session.get("history").status_code == 200
        assert session.post(
            f"practices/{view['id']}/cancel", json={"state_version": view["state_version"]},
        ).status_code == 202
        assert wait_for(session, view["id"], "incomplete")["report_id"] is None
        assert session.get(f"practices/{view['id']}/report").status_code == 409
        assert not list((tmp_path / "audio").iterdir())


@pytest.mark.parametrize("stage", ["empty", "recording", "asr", "tutor", "correction"])
def test_finish_early_publishes_report_and_keeps_the_last_turn(tmp_path, monkeypatch, stage):
    original_asr = Simulators.asr
    blocked = False

    async def delayed_asr(self, pcm, retry):
        nonlocal blocked
        if stage == "asr" and not blocked:
            blocked = True
            await asyncio.sleep(30)  # finish debe cancelar y recuperar esta transcripción
        return await original_asr(self, pcm, retry)

    monkeypatch.setattr(Simulators, "asr", delayed_asr)
    clock = TestClock()
    with client(Settings(tmp_path), clock) as session, started(session) as (view, stream):
        path = f"practices/{view['id']}"
        turn_id = None
        if stage != "empty":
            turn_id = stream.turn(end=stage != "recording")
        if stage == "asr":
            deadline = time.monotonic() + 2
            while not blocked:
                assert time.monotonic() < deadline
                time.sleep(.01)
        if stage in {"tutor", "correction"}:
            stream.get("tutor.audio_started")
        if stage == "correction":
            stream.get("tutor.audio_ended")
            view, _ = to_correction(session, clock, view, stream)
        view = practice(session, view["id"])
        response = session.post(f"{path}/finish", json={"state_version": view["state_version"]})
        assert response.status_code == 202, response.text
        operation = response.json()
        assert operation["type"] == "finish"
        completed = wait_for(session, view["id"], "completed")
        assert stream.get("report.ready")["payload"]["report_id"] == completed["report_id"]
        report = session.get(f"{path}/report").json()
        vocabulary = report["categories"]["vocabulary"]
        if stage == "empty":
            assert vocabulary["status"] == "not_evaluated"
        else:
            assert [(item["turn_id"], item["student_quote"], item["repetition"])
                    for item in vocabulary["observations"]] == [(turn_id, "I like this place", "review")]
        assert not list((tmp_path / "audio").iterdir())
        assert session.get("history").json()["items"][0]["report_available"]
        with connect(tmp_path) as db:
            saved = json.loads(db.execute("SELECT data FROM operations WHERE id = ?", (operation["id"],)).fetchone()[0])
            assert saved["status"] == "succeeded"
        assert session.post(f"{path}/finish", json={"state_version": completed["state_version"]}).status_code == 409
        assert create(session)  # el cierre también libera el cupo


@pytest.mark.parametrize("scenario,outcome", [
    ("report_fail_once", "completed"), ("commit_fail_once", "completed"), ("report_unavailable", "incomplete"),
])
def test_finish_early_retries_without_publishing_an_incomplete_report(tmp_path, scenario, outcome):
    with client(Settings(tmp_path, mode="demo", scenario=scenario), TestClock()) as session, started(session) as (view, stream):
        stream.turn()
        stream.get("tutor.audio_ended")
        path = f"practices/{view['id']}"
        assert session.post(f"{path}/finish", json={"state_version": view["state_version"]}).status_code == 202
        error = stream.get("practice.error")["payload"]
        failed = wait_for(session, view["id"], "recoverable_error")
        assert error["resume_state"] == "processing"
        assert session.get(f"{path}/report").status_code == 409
        assert session.post(f"{path}/retry", json={
            "state_version": failed["state_version"], "operation_id": error["operation_id"],
        }).status_code == 202
        result = wait_for(session, view["id"], outcome)
        assert session.get(f"{path}/report").status_code == (200 if outcome == "completed" else 409)
        assert not list((tmp_path / "audio").iterdir())
        assert (result["report_id"] is not None) == (outcome == "completed")


def test_corpus_copies_report_and_conversation_before_cleanup(tmp_path):
    clock = TestClock()
    with client(Settings(tmp_path, corpus_member="fixture-A"), clock) as session, started(session) as (view, stream):
        finish(session, clock, view, stream)
        result = wait_for(session, view["id"], "completed")
        manifest_file = tmp_path / "corpus" / view["id"] / "manifest.json"
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        assert manifest["member"] == "fixture-A" and manifest["simulation"] is True
        assert manifest["report"]["id"] == result["report_id"]
        assert any(turn["speaker"] == "student" for turn in manifest["transcript"])
        assert any(item["source"] == "conversation_temp" for item in manifest["audio"])
        assert all((manifest_file.parent / item["file"]).is_file() for item in manifest["audio"])
        assert not list((tmp_path / "audio").iterdir())
        assert session.get(f"corpus/{view['id']}/manifest.json").status_code == 404


def test_expired_retry_window_releases_slot(tmp_path):
    config = Settings(tmp_path, mode="demo", scenario="asr_fail_once")
    clock = TestClock()
    with client(config, clock) as session, started(session) as (view, stream):
        stream.turn()
        error = stream.get("practice.error")["payload"]
        failed = wait_for(session, view["id"], "recoverable_error")
        clock.value += config.retry_seconds
        response = session.post(f"practices/{view['id']}/retry", json={
            "state_version": failed["state_version"], "operation_id": error["operation_id"],
        })
        assert response.status_code == 409
        assert practice(session, view["id"])["reason_code"] == "RETRY_WINDOW_EXPIRED"
        assert not list((tmp_path / "audio").iterdir())
        create(session)


def test_restart_reconciles_unfinished_practice_and_orphan_bytes(tmp_path):
    with connect(tmp_path) as db:
        actor = seed_base_user(db)
        assert actor.consent_id == BASE_CONSENT_ID
        store = PracticeStore(db, actor)
        view = Practice(
            id=str(uuid4()), created_at=utc_now(), level="A2", topic_id="restaurant", duration_seconds=300,
            status=Status.READY, state_version=1, catalog_version=CATALOG.version,
            anchor_set_version=CATALOG.anchor_set_version,
        )
        store.create(view, CATALOG, corpus_member="original-member")
        store.transition(view, Status.CONVERSATION)
        audio = AudioStore(db, tmp_path, actor)
        audio.create(view.id, "conversation_temp", INPUT_RATE, SAMPLE)
        (audio.directory / "orphan.bin").write_bytes(b"fixture")
    with client(Settings(tmp_path)) as session:
        assert practice(session, view.id)["reason_code"] == "SERVER_RESTARTED"
        assert not list((tmp_path / "audio").iterdir())
        manifest = json.loads((tmp_path / "corpus" / view.id / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["member"] == "original-member"
        assert create(session)["id"] != view.id


def test_only_exact_student_quotes_become_correction_topics(tmp_path, monkeypatch):
    tutor_turn = None

    async def topics(self, practice, turns, retry):
        student = next(turn for turn in turns if turn.speaker == "student")
        base = {"category": "grammar", "severity": "error", "explanation_es": "Explicación."}
        return [
            {**base, "turn_id": student.id, "quote": "I invented this", "correction": "I invented it"},
            {**base, "turn_id": tutor_turn["id"], "quote": tutor_turn["text"][:12], "correction": "Other words"},
            {**base, "turn_id": student.id, "quote": "this place", "correction": "this place"},
            {**base, "turn_id": student.id, "quote": "i LIKE this", "correction": "I love this",
             "category": "vocabulary"},
        ]

    monkeypatch.setattr(Simulators, "correction_topics", topics)
    clock = TestClock()
    with client(Settings(tmp_path), clock) as session, started(session) as (view, stream):
        stream.turn()
        stream.get("transcript.updated")
        tutor_turn = stream.get("transcript.updated")["payload"]
        assert tutor_turn["speaker"] == "tutor"
        stream.get("tutor.audio_ended")
        view, state = to_correction(session, clock, view, stream)
        assert [(topic["student_quote"], topic["correction_en"]) for topic in state["topics"]] == [
            ("I like this", "I love this"),
        ]
