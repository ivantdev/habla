"""Tutor con Gemma 4 31B en llama-server (API compatible con OpenAI, streaming).

El prompt sale de docs/content/POLITICA-TUTOR.md (D-19) como `build_system_prompt` de
spikes/latencia-voz/bench.py, pero acepta cualquier tema: usa la ficha de docs/content/FICHAS.md si existe y,
si no, los objetivos del catálogo. El bloque de fase de cierre va después del historial, como en la propuesta §3.3
de la política medida en spikes/latencia-voz/calidad.py (`closing-tail`).
"""

from collections.abc import AsyncIterator
import json
from pathlib import Path
import re

import httpx

from ..contracts import Catalog, Practice, Turn


CONTENT = Path(__file__).resolve().parents[2] / "docs/content"
# Fin de frase seguido de espacio: sin `$`, un token que termina en punto no corta la frase a mitad del streaming.
SENTENCE_END = re.compile(r"[.!?…]+[\"')\]]*\s")
FIRST_CUT_WORDS = 8


def policy() -> str:
    return (CONTENT / "POLITICA-TUTOR.md").read_text(encoding="utf-8")


def phase_text(phase: str) -> str:
    return re.search(rf"\| `{phase}` \|[^|]*\| `([^`]*)` \|", policy()).group(1)


def objectives(practice: Practice, catalog: Catalog) -> dict:
    fichas = (CONTENT / "FICHAS.md").read_text(encoding="utf-8")
    for block in re.findall(r"```json\n(.*?)```", fichas, re.S):
        ficha = json.loads(block)
        if ficha.get("id") == practice.topic_id:
            return ficha["objectives_by_level"][practice.level]
    topic = next(topic for topic in catalog.topics if topic.id == practice.topic_id)
    return getattr(topic.objectives_by_level, practice.level).model_dump()


def system_prompt(practice: Practice, catalog: Catalog, phase: str) -> str:
    text = policy()
    template = re.search(r"### Prompt de sistema\n\n```text\n(.*?)```", text, re.S).group(1)
    guidance = re.search(rf"\| {practice.level} \|[^|]*\| `([^`]*)` \|", text).group(1)
    goals = objectives(practice, catalog)
    return (template
            .replace("{level_guidance}", guidance)
            .replace("{topic_scenario}", goals["scenario_en"])
            .replace("{vocabulary}", ", ".join(goals["vocabulary"]))
            .replace("{structures}", ", ".join(goals["structures"]))
            .replace("{starter_questions}", " ".join(goals["starter_questions"]))
            .replace("{phase_instructions}", phase_text(phase)))


def messages(practice: Practice, catalog: Catalog, turns: list[Turn], phase: str) -> list[dict]:
    if phase == "opening":
        return [{"role": "system", "content": system_prompt(practice, catalog, "opening")}]
    history: list[dict] = []
    for turn in turns:
        if turn.status == "partial" or not turn.text.strip():
            continue
        role = "user" if turn.speaker == "student" else "assistant"
        text = turn.text + (" [interrupted]" if turn.status == "interrupted" else "")
        if history and history[-1]["role"] == role:  # la plantilla de Gemma exige alternar
            history[-1]["content"] += " " + text
        else:
            history.append({"role": role, "content": text})
    result = [{"role": "system", "content": system_prompt(practice, catalog, "conversation")}, *history]
    if phase == "closing":
        result.append({"role": "system", "content": "CURRENT PHASE\n" + phase_text("closing")})
    return result


def split(text: str, start: int, first: bool) -> int | None:
    """Fin del siguiente fragmento para sintetizar, o None si hay que esperar más texto.

    La primera frase se corta antes (en una coma o tras ~8 palabras) para que el tutor empiece a sonar antes:
    Libra-TTS sintetiza el fragmento entero antes de devolver audio.
    """
    if match := SENTENCE_END.search(text, start):
        return match.end()
    if first:
        if (comma := text.find(", ", start)) >= 0 and len(text[start:comma].split()) >= 3:
            return comma + 2
        pending = text[start:]
        if len(pending.split()) > FIRST_CUT_WORDS and pending[-1].isspace():
            return len(text)
    return None


class Tutor:
    def __init__(self, client: httpx.AsyncClient, url: str):
        self.client = client
        self.url = url.rstrip("/")

    async def respond(self, practice: Practice, catalog: Catalog, turns: list[Turn], phase: str) -> AsyncIterator[str]:
        body = {
            "messages": messages(practice, catalog, turns, phase), "stream": True, "max_tokens": 150,
            "temperature": 0.7, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False},
        }
        text, spoken = "", 0
        async with self.client.stream("POST", f"{self.url}/v1/chat/completions", json=body) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                for choice in json.loads(line[6:]).get("choices", []):
                    text += (choice.get("delta") or {}).get("content") or ""
                while (end := split(text, spoken, spoken == 0)) is not None:
                    if sentence := clean(text[spoken:end]):
                        yield sentence
                    spoken = end
        if sentence := clean(text[spoken:]):
            yield sentence


def clean(text: str) -> str:
    """Texto hablado: sin markdown ni emojis, que Libra-TTS leería o pronunciaría mal."""
    text = re.sub(r"[*_#`]+", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", "", text)
    return re.sub(r"\s+([.,!?])", r"\1", " ".join(text.split()))
