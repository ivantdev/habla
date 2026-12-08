"""Corre una solución sobre el corpus, valida las citas y mide contra el gold.

Uso (desde spikes/gramatica/):
  ~/modelos-habla/venv/bin/python correr.py --sol llm --label gemma31-llm-v1 --reps 3
Guarda out/<label>-<fecha>.json (crudo) y .md (métricas y casos para adjudicar).
"""

import argparse
import json
import statistics
import subprocess
import time
from datetime import datetime
from pathlib import Path

from comun import filtrar
from corpus import cargar, resumen
from evaluar import emparejar, metricas

AQUI = Path(__file__).parent


def solucion(nombre: str):
    if nombre == "llm":
        import sol_llm
        return sol_llm.analizar
    if nombre.startswith("det-") or nombre.startswith("hibrido-"):
        import sol_hibrido
        return sol_hibrido.solucion(nombre)
    raise SystemExit(f"solución desconocida: {nombre}")


def vram() -> str:
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=index,memory.used", "--format=csv,noheader"],
                              capture_output=True, text=True, check=True).stdout.strip().replace("\n", "; ")
    except (OSError, subprocess.CalledProcessError):
        return "n/d"


def adjudicados(ruta: Path) -> set[tuple[str, str]]:
    """Archivo TSV turn_id<TAB>cita<TAB>valido|no_valido con los falsos positivos revisados a mano."""
    if not ruta.exists():
        return set()
    filas = [l.split("\t") for l in ruta.read_text().splitlines() if l.strip() and not l.startswith("#")]
    return {(f[0], f[1]) for f in filas if len(f) >= 3 and f[2].strip() == "valido"}


def correr_una(sesiones, analizar, cfg):
    emparejadas, rechazadas, tiempos, usos = [], [], [], []
    for s in sesiones:
        t0 = time.perf_counter()
        crudas, uso = analizar(s["turns"], s["level"], cfg)
        tiempos.append(time.perf_counter() - t0)
        usos.append(uso)
        validas, rech = filtrar(crudas, s["turns"], reparar=cfg["reparar"])
        emparejadas += [{**o, "session": s["id"]} for o in emparejar(s, validas)]
        rechazadas += [{**o, "session": s["id"]} for o in rech]
    return emparejadas, rechazadas, tiempos, usos


def informe_md(args, cfg, corpus_info, reps, media) -> str:
    claves = list(reps[0]["metricas"])
    md = [f"# {args.label}", "", f"- Fecha: {datetime.now():%Y-%m-%d %H:%M}", f"- Configuración: `{json.dumps(cfg)}`",
          f"- Corpus: `{args.corpus}` {corpus_info}", f"- VRAM al terminar: {reps[-1]['vram']}", "",
          "| Métrica | " + " | ".join(f"rep {i + 1}" for i in range(len(reps))) + " | media |",
          "|---|" + "---|" * (len(reps) + 1)]
    for k in claves:
        vals = [r["metricas"][k] for r in reps]
        md.append(f"| {k} | " + " | ".join(str(v) for v in vals) + f" | {media.get(k, '')} |")
    md += ["", "| Tiempo por sesión (s) | " + " | ".join(
        f"{statistics.mean(r['tiempos']):.1f} (máx {max(r['tiempos']):.1f})" for r in reps) + " |", ""]
    r = reps[0]
    md += ["## Falsos positivos de la repetición 1 (para adjudicar)", "",
           "Copia a `corpus/adjudicaciones.tsv` como `turn_id<TAB>cita<TAB>valido|no_valido`.", "",
           "| Turno | Cita | Resultado | Categoría | Explicación |", "|---|---|---|---|---|"]
    for o in r["emparejadas"]:
        if o["resultado"] != "tp":
            md.append(f"| {o['turn_id']} | «{o['quote']}» | {o['resultado']} | {o['category']} | {o.get('explanation_es', '')} |")
    md += ["", "## Rechazadas por la barrera (repetición 1)", "", "| Turno | Cita | Motivo |", "|---|---|---|"]
    md += [f"| {o.get('turn_id')} | «{o.get('quote')}» | {o['rechazo']} |" for o in r["rechazadas"]]
    md += ["", "## Errores del gold no encontrados (repetición 1)", ""]
    hallados = {(o["gold"]["turn_id"], o["gold"]["start"]) for o in r["emparejadas"] if o["resultado"] == "tp"}
    for s in r["sesiones"]:
        for g in s["gold"]:
            if g["tier"] != "aceptable" and (g["turn_id"], g["start"]) not in hallados:
                md.append(f"- {g['turn_id']} «{g['quote']}» → {g['correction']} ({g['category']}, {g['tier']})")
    md += ["", "## Muestra de aciertos con su explicación (repetición 1)", ""]
    md += [f"- {o['turn_id']} «{o['quote']}» ({o['category']}/{o.get('severity')}): {o.get('explanation_es')}"
           for o in r["emparejadas"] if o["resultado"] == "tp"][:15]
    return "\n".join(md) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sol", required=True, help="llm, det-lt, det-gec, hibrido-lt, hibrido-gec")
    p.add_argument("--label", required=True)
    p.add_argument("--corpus", default=str(AQUI / "corpus/sintetico.txt"))
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--llm-url", default="http://127.0.0.1:8081")
    p.add_argument("--temperature", type=float, default=0.2)
    p.add_argument("--max-tokens", type=int, default=2048, help="tope de la respuesta del LLM")
    p.add_argument("--prompt", default="llm-v1")
    p.add_argument("--contexto", action="store_true", help="el LLM ve también los turnos del tutor (no citables)")
    p.add_argument("--sin-reparar", action="store_true", help="no reparar citas con diferencias triviales")
    p.add_argument("--solo", help="ids de sesión separados por comas")
    args = p.parse_args()

    sesiones = cargar(args.corpus)
    if args.solo:
        sesiones = [s for s in sesiones if s["id"] in args.solo.split(",")]
    cfg = {"sol": args.sol, "llm_url": args.llm_url, "temperature": args.temperature, "max_tokens": args.max_tokens, "prompt": args.prompt,
           "contexto": args.contexto, "reparar": not args.sin_reparar}
    analizar = solucion(args.sol)
    adj = adjudicados(AQUI / "corpus/adjudicaciones.tsv")
    reps = []
    for i in range(args.reps):
        em, rech, tiempos, usos = correr_una(sesiones, analizar, {**cfg, "seed": 1000 + i})
        m = metricas(sesiones, em, rech, adj)
        reps.append({"metricas": m, "tiempos": tiempos, "usos": usos, "emparejadas": em, "rechazadas": rech,
                     "sesiones": sesiones, "vram": vram()})
        print(f"rep {i + 1}: precisión {m['precision']} recall {m['recall']} validez {m['validez_estructural']}"
              f" emitidas {m['emitidas']} tiempo medio {statistics.mean(tiempos):.1f} s", flush=True)
    media = {k: round(statistics.mean(r["metricas"][k] for r in reps), 3)
             for k, v in reps[0]["metricas"].items() if isinstance(v, (int, float)) and all(
                 isinstance(r["metricas"][k], (int, float)) for r in reps)}
    out = AQUI / "out"
    out.mkdir(exist_ok=True)
    base = out / f"{args.label}-{datetime.now():%Y%m%d-%H%M%S}"
    sin_sesiones = [{k: v for k, v in r.items() if k != "sesiones"} for r in reps]
    base.with_suffix(".json").write_text(json.dumps({"cfg": cfg, "reps": sin_sesiones, "media": media},
                                                    ensure_ascii=False, indent=1, default=str))
    base.with_suffix(".md").write_text(informe_md(args, cfg, resumen(sesiones), reps, media))
    print(f"guardado {base}.json y .md")


if __name__ == "__main__":
    main()
