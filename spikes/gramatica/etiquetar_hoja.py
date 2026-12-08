"""Propone con un LLM local el nivel (c/e/a) de cada corrección de la hoja de S&I y lo explica en español.

La hoja de S&I no puede salir del equipo (licencia), así que el anotador es un llama-server local.
Se usa Qwen3.8 27B y no Gemma: Gemma es el analizador que se mide con esta hoja.
La propuesta se copia en «nivel» (si está vacío) y en «nivel_qwen», que no se toca, para que una
persona revise «nivel» con la explicación en «explicacion_es». La hoja original se guarda como
<hoja>.vacia.tsv la primera vez.

Uso (con ./servidores.sh qwen27 en marcha):
  python etiquetar_hoja.py <derivados>/sandi-dev-A2B1-50.hoja.tsv
"""

import argparse
import csv
import shutil
from pathlib import Path

from sol_llm import chat

SISTEMA = """You help annotate corrections made by Cambridge examiners to transcripts of spoken English by learners (CEFR {level}).
Examiners corrected everything. Our product must only flag some errors, so classify ONE correction with exactly one level:

- c (comprehension): the error changes the meaning, or a native listener would understand something different or would struggle to understand. Examples: "my sister is embarrassed" (meaning pregnant), "I'm boring" (meaning bored), "I assist to meetings" (meaning attend), "actually" used for "currently".
- e (error): a teacher would mark it as wrong in SPOKEN English, but the meaning is clear. Examples: "Yesterday I go", "the people is", "more cheap", "I have 30 years", a missing article or a wrong preposition that does not confuse.
- a (acceptable): normal variation in spoken English or a matter of style, not a real error. It must NOT be flagged. Examples: "gonna", "there's two", "me and my wife", "less people", "that" vs "which", sentence fragments, self-corrections, repetitions, an optional comma-like word, a correction that only makes the sentence more formal or more written.

Judge it as speech heard in a conversation, not as written text. If the correction is right but the original would sound natural to a native speaker in casual speech, choose a.
The fragment marks the correction as [said → corrected]; "said" may be empty (something missing) and "corrected" may be empty (something extra).

Answer in JSON. In "explicacion_es", write 1-2 short sentences in Spanish for a Spanish speaker with basic English: what the student meant, what the examiner changed, and why you chose the level."""

ESQUEMA = {
    "type": "object",
    "properties": {"nivel": {"enum": ["c", "e", "a"]}, "explicacion_es": {"type": "string"}},
    "required": ["nivel", "explicacion_es"],
}


def proponer(fila: dict, cfg: dict) -> dict:
    usuario = (f"Question the student answered: {fila['pregunta']}\n"
               f"Fragment: {fila['fragmento']}\n"
               f"Automatic error type (ERRANT): {fila['tipo_errant']}")
    salida, _ = chat(cfg, SISTEMA.replace("{level}", fila["cefr"]), usuario, ESQUEMA)
    return salida


def etiquetar(hoja: Path, cfg: dict, proponer=proponer):
    with hoja.open(encoding="utf-8", newline="") as f:
        lector = csv.DictReader(f, delimiter="\t")
        campos, filas = list(lector.fieldnames), list(lector)
    for nuevo in ["nivel_qwen", "explicacion_es"]:
        if nuevo not in campos:
            campos.insert(campos.index("nota"), nuevo)
    respaldo = hoja.with_suffix(".vacia.tsv")
    if not respaldo.exists():
        shutil.copy(hoja, respaldo)
    for i, fila in enumerate(filas, 1):
        if fila.get("nivel_qwen"):
            continue  # ya propuesta en una corrida anterior
        p = proponer(fila, cfg)
        fila["nivel_qwen"], fila["explicacion_es"] = p["nivel"], " ".join(p["explicacion_es"].split())
        if not fila["nivel"].strip():
            fila["nivel"] = p["nivel"]
        print(f"{i}/{len(filas)} {fila['id']}: {p['nivel']}", flush=True)
        # Se reescribe en cada fila para poder interrumpir y continuar.
        with hoja.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=campos, delimiter="\t")
            w.writeheader()
            w.writerows(filas)
    conteo = {n: sum(f["nivel_qwen"] == n for f in filas) for n in "cea"}
    print(f"Propuestas: {conteo}. Revisa «nivel» en {hoja}; «nivel_qwen» guarda la propuesta original.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("hoja", type=Path)
    p.add_argument("--llm-url", default="http://127.0.0.1:8081")
    args = p.parse_args()
    etiquetar(args.hoja, {"llm_url": args.llm_url, "temperature": 0.0, "max_tokens": 512, "seed": 7})


if __name__ == "__main__":
    main()
