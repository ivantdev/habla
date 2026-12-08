"""Analizador de gramática y vocabulario (D-20) y comprobación de repeticiones con Gemma en llama-server.

`analyze` copia la solución A de spikes/gramatica/sol_llm.py con la configuración de D-20: prompt
`llm-v2-estricto` (copiado en prompts/), turnos del tutor como contexto no citable, `turn_id` limitado por esquema
a los turnos del estudiante y temperatura 0,2. La barrera de citas se aplica después, en `habla.correction`.
"""

import json
from pathlib import Path

import httpx

from ..contracts import Turn


PROMPT = Path(__file__).with_name("prompts") / "gramatica-llm-v2-estricto.txt"
CHECK = """You check a spoken repetition exercise for a Spanish speaker learning English.
The student had to repeat this target phrase: "{expected}"
The speech recognizer heard: "{said}"
Decide if the student said the target phrase correctly. Accept valid variants with the same grammar and words, such as
contractions (I am / I'm), capitalization, punctuation, numbers written as digits and small hesitations.
Reject it if a word that the target corrects is still wrong or missing.
If it is not correct, give a hint in English: one short sentence (at most 12 words) that says what to change,
without repeating the whole phrase."""


def schema(turn_ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"observations": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "turn_id": {"enum": turn_ids},
                "quote": {"type": "string"},
                "category": {"enum": ["grammar", "vocabulary"]},
                "severity": {"enum": ["comprension", "error"]},
                "correction": {"type": "string"},
                "explanation_es": {"type": "string"},
            },
            "required": ["turn_id", "quote", "category", "severity", "correction", "explanation_es"],
        }}},
        "required": ["observations"],
    }


def conversation(turns: list[Turn]) -> str:
    """Turnos del tutor sin id (no citables) y del estudiante con su id."""
    return "\n".join(
        f"[{turn.id}] Student: {turn.text}" if turn.speaker == "student" else f"Tutor: {turn.text}"
        for turn in turns if turn.status != "partial" and turn.text.strip()
    )


class Grammar:
    def __init__(self, client: httpx.AsyncClient, url: str):
        self.client = client
        self.url = url.rstrip("/")

    async def _json(self, system: str, user: str, schema: dict, max_tokens: int) -> dict:
        response = await self.client.post(f"{self.url}/v1/chat/completions", json={
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2, "max_tokens": max_tokens, "seed": 1000,
            "response_format": {"type": "json_schema", "json_schema": {"name": "salida", "schema": schema}},
            "chat_template_kwargs": {"enable_thinking": False},
        })
        response.raise_for_status()
        return json.loads(response.json()["choices"][0]["message"]["content"])

    async def analyze(self, turns: list[Turn], level: str) -> list[dict]:
        student = [turn.id for turn in turns if turn.speaker == "student" and turn.status == "final" and turn.text.strip()]
        if not student:
            return []
        system = PROMPT.read_text(encoding="utf-8").replace("{level}", level)
        user = ("Conversation (tutor lines are only context; report errors only in the student turns "
                "that have an id):\n" + conversation(turns))
        return (await self._json(system, user, schema(student), 2048))["observations"]

    async def check_repetition(self, expected: str, said: str) -> tuple[bool, str | None]:
        answer = await self._json(
            CHECK.format(expected=expected, said=said), "Answer with JSON.",
            {"type": "object", "properties": {"correct": {"type": "boolean"}, "hint": {"type": "string"}},
             "required": ["correct", "hint"]},
            120,
        )
        return bool(answer["correct"]), (answer["hint"].strip() or None) if not answer["correct"] else None
