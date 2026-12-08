"""Adaptadores reales del MVP (D-21), con la misma interfaz que `habla.simulators.Simulators`.

- `voz`: servicio local de STT (Cohere Transcribe 2.0), TTS (Libra-TTS) y fonética (servicios/voz).
- `tutor`: Gemma 4 31B en llama-server, con la política del tutor (D-19) y sus fases.
- `gramatica`: analizador D-20 (llm-v2-estricto) y comprobación de repeticiones.
"""

from contextlib import asynccontextmanager

import httpx

from ..config import Settings
from ..errors import PlatformError
from .gramatica import Grammar
from .tutor import Tutor
from .voz import Voice


@asynccontextmanager
async def service(stage: str):
    """Convierte las caídas de un servicio local en un error reintentable de la plataforma."""
    try:
        yield
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise PlatformError(
            503, f"{stage.upper()}_UNAVAILABLE", "Un servicio local de voz o del modelo no respondió.",
            retryable=True,
        ) from error


class RealAdapters:
    def __init__(self, settings: Settings):
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(settings.model_seconds, connect=2))
        self.voice = Voice(self.client, settings.voice_url)
        self.tutor_llm = Tutor(self.client, settings.llm_url)
        self.grammar = Grammar(self.client, settings.llm_url)

    def fault(self, stage: str, retry: bool) -> None:
        """Solo los simuladores inyectan fallos."""

    async def aclose(self) -> None:
        await self.client.aclose()

    async def asr(self, pcm: bytes, retry: bool) -> dict:
        async with service("asr"):
            return await self.voice.asr(pcm)

    async def tutor(self, practice, catalog, turns, phase: str, retry: bool):
        async with service("tutor"):
            async for sentence in self.tutor_llm.respond(practice, catalog, turns, phase):
                yield sentence

    async def tts(self, text: str, retry: bool, slow: bool = False) -> bytes:
        async with service("tts"):
            return await self.voice.tts(text, slow)

    async def phonetics_partial(self, pcm: bytes) -> str:
        return await self.voice.phonetics_partial(pcm)

    async def phonetics_words(self, pcm: bytes, words: list[dict]) -> list[dict]:
        return await self.voice.phonetics_words(pcm, words)

    async def phonetics_phrase(self, pcm: bytes, text: str) -> dict:
        return await self.voice.phonetics_phrase(pcm, text)

    async def correction_topics(self, practice, turns, retry: bool) -> list[dict]:
        async with service("report"):
            return await self.grammar.analyze(turns, practice.level)

    async def check_repetition(self, expected: str, said: str) -> tuple[bool, str | None]:
        async with service("tutor"):
            return await self.grammar.check_repetition(expected, said)
