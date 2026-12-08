"""Hoja para reetiquetar una muestra de correcciones de S&I con los niveles de la guía (c/e/a).

S&I corrige todo; para medir recall con RNF-06 hace falta saber cuáles de sus correcciones
cambian el significado (c), son errores claros que no lo cambian (e) o son variación aceptable
del habla (a). La hoja no muestra qué señaló el modelo, para no sesgar la anotación.

Uso:
  python hoja_anotacion.py <corpus sandi> --n 150     -> <corpus>.hoja.tsv para rellenar la columna «nivel»
  python hoja_anotacion.py <corpus sandi> --recall out/sandi-...json   -> recall por nivel con la hoja rellena
"""

import argparse
import csv
import json
import random
from pathlib import Path

from corpus import cargar

CONTEXTO = 8  # palabras a cada lado


def fragmento(texto: str, g: dict) -> str:
    antes = texto[:g["start"]].split()[-CONTEXTO:]
    despues = texto[g["end"]:].split()[:CONTEXTO]
    return " ".join(antes + [f"[{g['quote']} → {g['correction']}]"] + despues)


def hoja(ruta: Path, n: int, semilla: int):
    sesiones = cargar(ruta)
    items = [(s, g) for s in sesiones for g in s["gold"]]
    muestra = sorted(random.Random(semilla).sample(items, min(n, len(items))),
                     key=lambda x: (x[1]["turn_id"], x[1]["start"]))
    salida = ruta.with_suffix(".hoja.tsv")
    with salida.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "cefr", "pregunta", "fragmento", "tipo_errant", "nivel", "nota"])
        for s, g in muestra:
            textos = {t["id"]: t for t in s["turns"]}
            idx = s["turns"].index(textos[g["turn_id"]])
            pregunta = " ".join((s["turns"][idx - 1]["text"] if idx else "").replace("\\n", " ").split())
            w.writerow([f"{g['turn_id']}:{g['start']}", s["level"], pregunta,
                        fragmento(textos[g["turn_id"]]["text"], g), g["note"], "", ""])
    print(f"{len(muestra)} correcciones -> {salida}\nRellena «nivel» con c, e o a (ver GUIA-ANOTACION.md).")


def recall(ruta: Path, corrida: Path, columna: str = "nivel"):
    with ruta.with_suffix(".hoja.tsv").open(encoding="utf-8") as f:
        niveles = {r["id"]: r[columna].strip() for r in csv.DictReader(f, delimiter="\t") if r[columna].strip()}
    d = json.loads(corrida.read_text())
    for i, rep in enumerate(d["reps"], 1):
        hallados = {f"{o['gold']['turn_id']}:{o['gold']['start']}" for o in rep["emparejadas"] if o["resultado"] == "tp"}
        partes = []
        for nombre, incluye in [("comprensión (c)", "c"), ("amplio (c+e)", "ce"), ("aceptables señalados (a)", "a")]:
            ids = [k for k, v in niveles.items() if v in incluye]
            partes.append(f"{nombre}: {sum(k in hallados for k in ids)}/{len(ids)}")
        print(f"rep {i} — " + "; ".join(partes))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("corpus", type=Path)
    p.add_argument("--n", type=int, default=150)
    p.add_argument("--semilla", type=int, default=7)
    p.add_argument("--recall", type=Path, help="JSON de una corrida de correr.py sobre el mismo corpus")
    p.add_argument("--columna", default="nivel", help="nivel (revisado) o nivel_qwen (propuesta de etiquetar_hoja.py)")
    args = p.parse_args()
    if args.recall:
        recall(args.corpus, args.recall, args.columna)
    else:
        hoja(args.corpus, args.n, args.semilla)


if __name__ == "__main__":
    main()
