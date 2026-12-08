"""Cliente del servicio local de voz (servicios/voz/servicio.py): STT, TTS y fonética.

El servicio corre en otro entorno (torch y la rama main de transformers) y recibe PCM s16le mono de 16 kHz.
"""

import base64

import httpx

from ..simulators import TUTOR_RATE


class Voice:
    def __init__(self, client: httpx.AsyncClient, url: str):
        self.client = client
        self.url = url.rstrip("/")

    async def asr(self, pcm: bytes) -> dict:
        response = await self.client.post(f"{self.url}/asr", content=pcm)
        response.raise_for_status()
        data = response.json()
        return {"text": " ".join(data["text"].split()), "words": data["words"]}

    async def tts(self, text: str, slow: bool) -> bytes:
        response = await self.client.post(f"{self.url}/tts", json={"text": text, "slow": slow, "rate": TUTOR_RATE})
        response.raise_for_status()
        return response.content

    async def phonetics_partial(self, pcm: bytes) -> str:
        response = await self.client.post(f"{self.url}/fonetica/libre", content=pcm)
        response.raise_for_status()
        return response.json()["ipa"]

    async def phonetics_words(self, pcm: bytes, words: list[dict]) -> list[dict]:
        response = await self.client.post(f"{self.url}/fonetica/palabras", json={
            "pcm_b64": base64.b64encode(pcm).decode("ascii"), "words": words,
        })
        response.raise_for_status()
        return response.json()["words"]

    async def phonetics_phrase(self, pcm: bytes, text: str) -> dict:
        response = await self.client.post(f"{self.url}/fonetica/frase", json={
            "pcm_b64": base64.b64encode(pcm).decode("ascii"), "text": text,
        })
        response.raise_for_status()
        return response.json()
