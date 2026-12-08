"""Adaptadores de desarrollo sin GPU. Solo consumen PCM sintético en la demo web.

Tienen la misma interfaz que los adaptadores reales de `habla/adapters/` (D-21).
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass

from .contracts import Catalog, Practice, Turn
from .errors import PlatformError
from .fixtures import tone


TUTOR_RATE = 24_000
CLOSING = "Time is up, great practice today! Now let's move on to a short grammar and vocabulary correction."


@dataclass(frozen=True)
class Simulators:
    scenario: str

    def fault(self, stage: str, retry: bool) -> None:
        if (self.scenario == f"{stage}_fail_once" and not retry) or (
            stage == "report" and self.scenario == "report_unavailable"
        ):
            raise PlatformError(
                503, f"{stage.upper()}_UNAVAILABLE", "Falló una operación simulada.", retryable=True,
            )

    async def asr(self, pcm: bytes, retry: bool) -> dict:
        self.fault("asr", retry)
        if not any(pcm):
            return {"text": "", "words": []}
        return {"text": "I like this place.", "words": [
            {"text": word, "start": 0.02 * index, "end": 0.02 * (index + 1)}
            for index, word in enumerate(("I", "like", "this", "place."))
        ]}

    async def tutor(
        self, practice: Practice, catalog: Catalog, turns: list[Turn], phase: str, retry: bool,
    ) -> AsyncIterator[str]:
        self.fault("tutor", retry)
        if phase == "closing":
            yield CLOSING
            return
        topic = next(topic for topic in catalog.topics if topic.id == practice.topic_id)
        yield getattr(topic.objectives_by_level, practice.level).starter_questions[0]

    async def tts(self, text: str, retry: bool, slow: bool = False) -> bytes:
        self.fault("tts", retry)
        return tone(TUTOR_RATE, 400 + len(text), 320)

    async def phonetics_partial(self, pcm: bytes) -> str:
        return "aɪlaɪkðɪs"

    async def phonetics_words(self, pcm: bytes, words: list[dict]) -> list[dict]:
        return [{"word": item["text"], "start": item["start"], "end": item["end"], "heard": "aɪ",
                 "expected": "aɪ", "differences": 0} for item in words]

    async def phonetics_phrase(self, pcm: bytes, text: str) -> dict:
        return {"word": text, "heard": "aɪlaɪkðɪspleɪs", "expected": "aɪɹɪəlilaɪkðɪspleɪs", "differences": 4}

    async def correction_topics(self, practice: Practice, turns: list[Turn], retry: bool) -> list[dict]:
        self.fault("report", retry)
        return [
            {"turn_id": turn.id, "quote": turn.text.rstrip("."), "category": "vocabulary", "severity": "error",
             "correction": "I really like this place",
             "explanation_es": "Ejemplo simulado. Añade un adverbio para reforzar lo que sientes."}
            for turn in turns if turn.speaker == "student" and turn.status == "final" and turn.text
        ][:1]

    async def check_repetition(self, expected: str, said: str) -> tuple[bool, str | None]:
        return False, "Listen and say every word."
