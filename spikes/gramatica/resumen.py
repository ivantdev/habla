"""Tabla comparativa con la media de la última corrida de cada etiqueta en out/."""

import json
from pathlib import Path

COLUMNAS = ["emitidas", "validez_estructural", "precision", "recall", "recall_comprension",
            "precision_grammar", "recall_grammar", "precision_vocabulary", "recall_vocabulary",
            "fp_aceptable", "fp_en_turnos_limpios", "palabras_por_cita_tp", "palabras_por_cita_gold", "categoria_correcta_en_tp", "explicacion_en_espanol"]


def main():
    ultimas = {}
    for f in sorted(Path(__file__).parent.glob("out/*.json")):
        if f.name.startswith(("asr-", "sandi-")):  # S&I: cifras que no se publican (licencia)
            continue
        ultimas[f.name.rsplit("-", 2)[0]] = f
    print("| Corrida | reps | t/sesión (s) | " + " | ".join(COLUMNAS) + " |")
    print("|---|---|---|" + "---|" * len(COLUMNAS))
    for label, f in ultimas.items():
        d = json.loads(f.read_text())
        t = [x for r in d["reps"] for x in r["tiempos"]]
        tps = [o for r in d["reps"] for o in r["emparejadas"] if o["resultado"] == "tp"]
        if tps:  # calculadas aquí para incluir corridas anteriores a la métrica
            d["media"]["palabras_por_cita_tp"] = round(sum(len(o["quote"].split()) for o in tps) / len(tps), 2)
            d["media"]["palabras_por_cita_gold"] = round(sum(len(o["gold"]["quote"].split()) for o in tps) / len(tps), 2)
        fila = [str(d["media"].get(c, "")) for c in COLUMNAS]
        print(f"| {label} | {len(d['reps'])} | {sum(t) / len(t):.1f} | " + " | ".join(fila) + " |")


if __name__ == "__main__":
    main()
