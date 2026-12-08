"""Solución D: un detector propone fragmentos y el LLM decide cuáles publicar y los explica.

- det-lt / det-gec: el detector solo (subproducto, sin LLM). La explicación es la sugerencia
  del detector, para pasar la barrera; no es una explicación pedagógica.
- hibrido-lt / hibrido-gec: detector → LLM juez (prompts/juez-v1.txt). La cita es siempre la
  del detector; el LLM no puede cambiarla.
"""

from functools import partial

from comun import turnos_estudiante
from detectores import DETECTORES
from sol_llm import PROMPTS, chat, lineas


def esquema_juez(ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"decisions": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "candidate_id": {"enum": ids},
                "keep": {"type": "boolean"},
                "category": {"enum": ["grammar", "vocabulary"]},
                "severity": {"enum": ["comprension", "error"]},
                "correction": {"type": "string"},
                "explanation_es": {"type": "string"},
            },
            "required": ["candidate_id", "keep", "category", "severity", "correction", "explanation_es"],
        }}},
        "required": ["decisions"],
    }


def solo_detector(detector, turnos, nivel, cfg):
    cands = DETECTORES[detector](turnos_estudiante(turnos))
    return [{"turn_id": c["turn_id"], "quote": c["quote"], "category": c["category"],
             "correction": c["suggestion"] or "", "explanation_es": f"Sugerencia del detector: «{c['suggestion']}» ({c['rule']})."}
            for c in cands], {"candidatos": len(cands)}


def hibrido(detector, turnos, nivel, cfg):
    turnos = turnos_estudiante(turnos)
    cands = DETECTORES[detector](turnos)
    if not cands:
        return [], {"candidatos": 0}
    ids = [f"c{i + 1}" for i in range(len(cands))]
    lista = "\n".join(f"[{i}] turn {c['turn_id']}: fragment «{c['quote']}» → suggestion «{c['suggestion']}» ({c['rule']})"
                      for i, c in zip(ids, cands))
    sistema = (PROMPTS / f"{cfg.get('prompt_juez', 'juez-v1')}.txt").read_text().replace("{level}", nivel)
    usuario = f"Student turns:\n{lineas(turnos)}\n\nCandidates:\n{lista}"
    salida, uso = chat(cfg, sistema, usuario, esquema_juez(ids))
    por_id = dict(zip(ids, cands))
    obs = []
    vistos = set()
    for d in salida["decisions"]:
        c = por_id.get(d["candidate_id"])
        if c is None or not d["keep"] or d["candidate_id"] in vistos:
            continue
        vistos.add(d["candidate_id"])
        obs.append({"turn_id": c["turn_id"], "quote": c["quote"], "category": d["category"],
                    "severity": d["severity"], "correction": d["correction"], "explanation_es": d["explanation_es"]})
    return obs, {**uso, "candidatos": len(cands), "decisiones": len(salida["decisions"])}


def solucion(nombre: str):
    modo, detector = nombre.split("-", 1)
    return partial(solo_detector if modo == "det" else hibrido, detector)
