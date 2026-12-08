"""Solución A: un LLM local (llama-server) revisa todos los turnos del estudiante de una vez
y devuelve observaciones con salida JSON forzada por esquema."""

import json
from pathlib import Path

import httpx

from comun import turnos_estudiante

PROMPTS = Path(__file__).parent / "prompts"


def esquema(turn_ids: list[str]) -> dict:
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


def chat(cfg: dict, sistema: str, usuario: str, schema: dict) -> tuple[dict, dict]:
    body = {
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
        "temperature": cfg["temperature"], "max_tokens": cfg.get("max_tokens", 2048),
        "response_format": {"type": "json_schema", "json_schema": {"name": "salida", "schema": schema}},
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if cfg.get("seed") is not None:
        body["seed"] = cfg["seed"]
    r = httpx.post(f"{cfg['llm_url']}/v1/chat/completions", json=body, timeout=300)
    r.raise_for_status()
    data = r.json()
    texto = data["choices"][0]["message"]["content"]
    uso = {**data.get("usage", {}), "finish_reason": data["choices"][0].get("finish_reason")}
    return json.loads(texto), uso


def lineas(turnos: list[dict]) -> str:
    return "\n".join(f"[{t['id']}] {t['text']}" for t in turnos)


def conversacion(turnos: list[dict]) -> str:
    """Turnos del tutor sin id (no citables) y del estudiante con su id."""
    finales = [t for t in turnos if t["status"] == "final"]
    return "\n".join(f"[{t['id']}] Student: {t['text']}" if t["speaker"] == "student" else f"Tutor: {t['text']}"
                     for t in finales)


def analizar(turnos: list[dict], nivel: str, cfg: dict) -> tuple[list[dict], dict]:
    """Recibe la conversación; solo los turnos finales del estudiante son citables."""
    estudiante = turnos_estudiante(turnos)
    if not estudiante:
        return [], {}
    sistema = (PROMPTS / f"{cfg.get('prompt', 'llm-v1')}.txt").read_text().replace("{level}", nivel)
    if cfg.get("contexto"):
        usuario = ("Conversation (tutor lines are only context; report errors only in the student turns "
                   "that have an id):\n" + conversacion(turnos))
    else:
        usuario = "Student turns:\n" + lineas(estudiante)
    salida, uso = chat(cfg, sistema, usuario, esquema([t["id"] for t in estudiante]))
    return salida["observations"], uso
