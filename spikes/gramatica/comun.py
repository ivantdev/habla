"""Interfaz común de las soluciones y barrera de citas (S09-RF-03, S09-RF-04, C-06).

Una solución recibe los turnos finales del estudiante y devuelve observaciones crudas:
{turn_id, quote, category, severity?, correction?, explanation_es}. Aquí se reparan las
citas con diferencias triviales, se validan como `report_validation.validate_draft`
(rama sebastian/s00-arquitectura) y se agrupan en las dos categorías de C-06.
"""

import re

CATEGORIAS = ("grammar", "vocabulary")


def turnos_estudiante(turnos: list[dict]) -> list[dict]:
    return [t for t in turnos if t["speaker"] == "student" and t["status"] == "final" and t["text"].strip()]


def _normal(texto: str) -> tuple[str, list[int]]:
    """Minúsculas, comillas rectas y espacios simples; devuelve también el mapa a offsets originales."""
    salida, mapa = [], []
    for i, ch in enumerate(texto):
        ch = {"’": "'", "‘": "'", "“": '"', "”": '"'}.get(ch, ch).lower()
        if ch.isspace():
            if salida and salida[-1] == " ":
                continue
            ch = " "
        salida.append(ch)
        mapa.append(i)
    return "".join(salida), mapa


def reparar_cita(obs: dict, textos: dict[str, str]) -> dict:
    """Si la cita difiere solo en mayúsculas, comillas, espacios o puntuación de los bordes,
    la sustituye por el fragmento literal del turno. No inventa texto: si no aparece, la deja igual."""
    texto = textos.get(obs.get("turn_id"))
    cita = (obs.get("quote") or "").strip()
    if texto is None or not cita or cita in texto:
        return obs
    norm, mapa = _normal(texto)
    buscada = _normal(cita.strip(" .,!?;:\"'"))[0].strip()
    i = norm.find(buscada) if buscada else -1
    if i < 0:
        return obs
    literal = texto[mapa[i]:mapa[i + len(buscada) - 1] + 1]
    return {**obs, "quote": literal, "quote_reparada": True}


def validar(obs: dict, textos: dict[str, str]) -> str | None:
    """Devuelve el motivo de rechazo o None si la observación puede publicarse."""
    if obs.get("category") not in CATEGORIAS:
        return "categoria"
    if obs.get("turn_id") not in textos:
        return "turno"  # inexistente, del tutor o no final
    cita = obs.get("quote") or ""
    if not cita.strip():
        return "cita_vacia"
    if cita not in textos[obs["turn_id"]]:
        return "cita_inexistente"
    if not (obs.get("explanation_es") or "").strip():
        return "sin_explicacion"
    return None


def filtrar(observaciones: list[dict], turnos: list[dict], reparar: bool = True) -> tuple[list[dict], list[dict]]:
    textos = {t["id"]: t["text"] for t in turnos_estudiante(turnos)}
    validas, rechazadas = [], []
    for obs in observaciones:
        if reparar:
            obs = reparar_cita(obs, textos)
        motivo = validar(obs, textos)
        (rechazadas if motivo else validas).append({**obs, "rechazo": motivo} if motivo else obs)
    return validas, rechazadas


def categorias(validas: list[dict], turnos: list[dict]) -> dict:
    """Forma de C-06: {grammar|vocabulary: {status, observations}}."""
    evaluable = bool(turnos_estudiante(turnos))
    salida = {}
    for nombre in CATEGORIAS:
        obs = [o for o in validas if o["category"] == nombre]
        estado = "not_evaluated" if not evaluable else "observations" if obs else "no_supported_observations"
        salida[nombre] = {"status": estado, "observations": obs}
    return salida


def es_espanol(texto: str) -> bool:
    palabras = re.findall(r"[a-záéíóúñü]+", texto.lower())
    comunes = {"el", "la", "de", "que", "en", "se", "es", "los", "las", "un", "una", "por", "para", "con", "del", "no", "lo"}
    return bool(re.search(r"[áéíóúñ¿¡]", texto)) or sum(p in comunes for p in palabras) >= 2
