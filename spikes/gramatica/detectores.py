"""Detectores de la solución D: proponen fragmentos con offsets exactos dentro de cada turno.

Candidato: {turn_id, start, end, quote, suggestion, rule, category}. La cita sale del texto
del turno, así que es literal por construcción.
- LanguageTool 6.6 local (servidor HTTP en :8010, se arranca solo si no responde).
- GEC: pszemraj/flan-t5-large-grammar-synthesis (CPU) + ERRANT para alinear y tipar las ediciones.
"""

import os
import re
import subprocess
import time
from pathlib import Path

import httpx

LT_DIR = Path(os.environ.get("LT_DIR", Path.home() / "modelos-habla/datos/LanguageTool-6.6"))
LT_URL = "http://127.0.0.1:8010"
# El ASR decide la puntuación y las mayúsculas; esas reglas solo meten ruido.
LT_CATEGORIAS_OFF = "PUNCTUATION,CASING,TYPOGRAPHY,STYLE,REDUNDANCY,MISC"
LT_REGLAS_OFF = "UPPERCASE_SENTENCE_START,WHITESPACE_RULE,EN_QUOTES,COMMA_PARENTHESIS_WHITESPACE,SENTENCE_FRAGMENT"
LT_LEXICAS = {"COLLOCATIONS", "CONFUSED_WORDS", "SEMANTICS", "FALSE_FRIENDS"}
GEC_MODELO = "pszemraj/flan-t5-large-grammar-synthesis"


def _candidato(turno, start, end, suggestion, rule, category):
    return {"turn_id": turno["id"], "start": start, "end": end, "quote": turno["text"][start:end],
            "suggestion": suggestion, "rule": rule, "category": category}


# --- LanguageTool ---------------------------------------------------------------

def _lt_arriba() -> bool:
    try:
        return httpx.get(f"{LT_URL}/v2/languages", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def arrancar_lt():
    if _lt_arriba():
        return
    subprocess.Popen(["java", "-cp", str(LT_DIR / "languagetool-server.jar"), "org.languagetool.server.HTTPServer",
                      "--port", "8010", "--allow-origin"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if _lt_arriba():
            return
        time.sleep(1)
    raise RuntimeError("LanguageTool no arrancó en :8010")


def languagetool(turnos: list[dict]) -> list[dict]:
    arrancar_lt()
    candidatos = []
    for t in turnos:
        r = httpx.post(f"{LT_URL}/v2/check", timeout=30, data={
            "text": t["text"], "language": "en-US",
            "disabledCategories": LT_CATEGORIAS_OFF, "disabledRules": LT_REGLAS_OFF})
        r.raise_for_status()
        for m in r.json()["matches"]:
            sug = m["replacements"][0]["value"] if m["replacements"] else None
            cat = "vocabulary" if m["rule"]["category"]["id"] in LT_LEXICAS else "grammar"
            candidatos.append(_candidato(t, m["offset"], m["offset"] + m["length"], sug, m["rule"]["id"], cat))
    return candidatos


# --- GEC + ERRANT ---------------------------------------------------------------

_GEC = {}
# Tipos ERRANT que son cambio de palabra (léxicos); el resto se toma como gramática.
LEXICOS = {"R:NOUN", "R:VERB", "R:ADJ", "R:ADV", "R:OTHER", "R:PART"}
IGNORAR = ("ORTH", "PUNCT")  # mayúsculas y puntuación las decide el ASR


def _cargar_gec():
    if not _GEC:
        import errant
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        _GEC["tok"] = AutoTokenizer.from_pretrained(GEC_MODELO)
        _GEC["modelo"] = AutoModelForSeq2SeqLM.from_pretrained(GEC_MODELO).eval()
        _GEC["errant"] = errant.load("en")
    return _GEC


def corregir(oraciones: list[str]) -> list[str]:
    """Corrige con caché por oración: la salida es determinista (beam search) y en CPU es lenta."""
    pendientes = [o for o in dict.fromkeys(oraciones) if o not in _CACHE]
    if pendientes:
        _CACHE.update(zip(pendientes, _generar(pendientes)))
    return [_CACHE[o] for o in oraciones]


_CACHE: dict[str, str] = {}


def _generar(oraciones: list[str]) -> list[str]:
    import torch
    g = _cargar_gec()
    with torch.no_grad():
        enc = g["tok"](oraciones, return_tensors="pt", padding=True, truncation=True, max_length=256)
        out = g["modelo"].generate(**enc, max_new_tokens=128, num_beams=2)
    return g["tok"].batch_decode(out, skip_special_tokens=True)


def _oraciones(texto: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"[^.!?]+[.!?]*", texto) if m.group().strip()]


def gec(turnos: list[dict]) -> list[dict]:
    g = _cargar_gec()
    candidatos = []
    for t in turnos:
        spans = [(a + len(t["text"][a:b]) - len(t["text"][a:b].lstrip()), b) for a, b in _oraciones(t["text"])]
        originales = [t["text"][a:b].strip() for a, b in spans]
        for (base, _), orig, cor in zip(spans, originales, corregir(originales)):
            o = g["errant"].parse(orig, tokenise=True)
            c = g["errant"].parse(cor, tokenise=True)
            for e in g["errant"].annotate(o, c):
                if e.type[2:].startswith(IGNORAR):
                    continue
                ini, fin = e.o_start, e.o_end
                if ini == fin:  # inserción: se cita la palabra vecina
                    ini, fin = (ini - 1, ini) if ini > 0 else (ini, ini + 1)
                if fin > len(o):
                    continue
                a = base + o[ini].idx
                b = base + o[fin - 1].idx + len(o[fin - 1].text)
                cat = "vocabulary" if e.type in LEXICOS else "grammar"
                candidatos.append(_candidato(t, a, b, e.c_str or None, e.type, cat))
    return candidatos


DETECTORES = {"lt": languagetool, "gec": gec}
