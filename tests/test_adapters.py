"""Adaptadores reales (D-21) contra servicios locales simulados con httpx.MockTransport."""

import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from habla.adapters import RealAdapters
from habla.adapters.tutor import messages, split
from habla.config import Settings
from habla.contracts import Practice, Status, Turn, utc_now
from habla.errors import PlatformError
from habla.fixtures import CATALOG


def practice(topic="restaurant", level="A2"):
    return Practice(id="p", created_at=utc_now(), level=level, topic_id=topic, duration_seconds=300,
                    status=Status.CONVERSATION, state_version=2, catalog_version=CATALOG.version,
                    anchor_set_version=CATALOG.anchor_set_version)


def turn(text, speaker="student", status="final"):
    return Turn(id=str(uuid4()), practice_id="p", sequence=0, speaker=speaker, text=text, status=status,
                start_ms=0, end_ms=0)


def adapters(tmp_path, handler):
    real = RealAdapters(Settings(tmp_path, mode="real"))
    real.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    for part in (real.voice, real.tutor_llm, real.grammar):
        part.client = real.client
    return real


def stream(*pieces):
    lines = [f"data: {json.dumps({'choices': [{'delta': {'content': piece}}]})}" for piece in pieces]
    return httpx.Response(200, text="\n\n".join([*lines, "data: [DONE]"]) + "\n\n")


def test_tutor_prompt_phases_and_history():
    hello = turn("Hi! How are you?", speaker="tutor")
    student = turn("I am fine.")
    again = turn("And you?")
    cut = turn("Great to hear. So, tell me", speaker="tutor", status="interrupted")
    opening = messages(practice(), CATALOG, [], "opening")
    assert len(opening) == 1 and "Do not greet the student again" in opening[0]["content"]
    assert "casual restaurant" in opening[0]["content"]  # ficha de FICHAS.md
    closing = messages(practice(), CATALOG, [hello, student, again, cut, turn("", status="final")], "closing")
    assert [m["role"] for m in closing] == ["system", "assistant", "user", "assistant", "system"]
    assert closing[2]["content"] == "I am fine. And you?"  # la plantilla de Gemma exige alternar
    assert closing[3]["content"].endswith("[interrupted]")
    assert "grammar and vocabulary correction" in closing[-1]["content"]
    travel = messages(practice("travel"), CATALOG, [student], "conversation")
    assert "Practice talking about travel." in travel[0]["content"]  # sin ficha: objetivos del catálogo


@pytest.mark.parametrize("text,first,end", [
    ("Hello there! How", True, 13),
    ("Well, I see, nice", True, None),  # coma tras menos de 3 palabras: espera
    ("That sounds really good, what", True, 25),
    ("one two three four five six seven eight nine ", True, 45),
    ("one two three four five six seven eight nine ", False, None),
    ("It costs 3.5 dollars", True, None),  # sin espacio tras el punto no corta
])
def test_split_cuts_the_first_sentence_early(text, first, end):
    assert split(text, 0, first) == end


def test_tutor_streams_sentences_and_cleans_markdown(tmp_path):
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return stream("Hi", "! I'm *really* glad", " you're here 😊. What did", " you eat?")

    real = adapters(tmp_path, handler)

    async def run():
        return [s async for s in real.tutor(practice(), CATALOG, [], "opening", False)]

    assert asyncio.run(run()) == ["Hi!", "I'm really glad you're here.", "What did you eat?"]
    assert seen["body"]["stream"] and seen["body"]["chat_template_kwargs"] == {"enable_thinking": False}


def test_voice_service_requests(tmp_path):
    calls = []

    def handler(request):
        calls.append((request.url.path, request.content))
        if request.url.path == "/asr":
            return httpx.Response(200, json={"text": " He  do homework. ", "words": [{"text": "He", "start": 0, "end": 0.2}]})
        if request.url.path == "/tts":
            assert json.loads(request.content) == {"text": "Hi.", "slow": True, "rate": 24000}
            return httpx.Response(200, content=b"\x01\x00" * 10)
        if request.url.path == "/fonetica/libre":
            return httpx.Response(200, json={"ipa": "hiːduː"})
        return httpx.Response(200, json={"word": "he does", "heard": "hiːduː", "expected": "hiːdʌz", "differences": 2})

    real = adapters(tmp_path, handler)

    async def run():
        return (await real.asr(b"\0\0", False), await real.tts("Hi.", False, slow=True),
                await real.phonetics_partial(b"\0\0"), await real.phonetics_phrase(b"\0\0", "he does"))

    asr, tts, partial, phrase = asyncio.run(run())
    assert asr["text"] == "He do homework." and tts == b"\x01\x00" * 10 and partial == "hiːduː"
    assert phrase["differences"] == 2
    assert json.loads(calls[-1][1]) == {"pcm_b64": "AAA=", "text": "he does"}


def test_grammar_and_repetition_check_use_json_schema(tmp_path):
    student = turn("He do homework.")
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        schema = body["response_format"]["json_schema"]["schema"]
        if "observations" in schema["properties"]:
            content = {"observations": [{"turn_id": student.id, "quote": "He do", "category": "grammar",
                                         "severity": "error", "correction": "He does", "explanation_es": "x"}]}
        else:
            content = {"correct": False, "hint": "Add -s to the verb. "}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})

    real = adapters(tmp_path, handler)

    async def run():
        return (await real.correction_topics(practice(), [turn("What do you do?", speaker="tutor"), student], False),
                await real.check_repetition("he does homework", "he do homework"))

    observations, check = asyncio.run(run())
    assert observations[0]["correction"] == "He does" and check == (False, "Add -s to the verb.")
    analysis = bodies[0]
    assert analysis["temperature"] == 0.2
    assert analysis["response_format"]["json_schema"]["schema"]["properties"]["observations"]["items"][
        "properties"]["turn_id"] == {"enum": [student.id]}
    assert "CEFR A2" in analysis["messages"][0]["content"]
    assert "Tutor: What do you do?" in analysis["messages"][1]["content"]


def test_service_failures_become_retryable_platform_errors(tmp_path):
    real = adapters(tmp_path, lambda request: httpx.Response(503))

    async def run(call):
        return await call

    for call, code in [(real.asr(b"\0\0", False), "ASR_UNAVAILABLE"), (real.tts("Hi.", False), "TTS_UNAVAILABLE"),
                       (real.check_repetition("a", "b"), "TUTOR_UNAVAILABLE")]:
        with pytest.raises(PlatformError) as error:
            asyncio.run(run(call))
        assert error.value.code == code and error.value.retryable
