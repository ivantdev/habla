"""Convierte Speak & Improve Corpus 2025 al formato de corpus/GUIA-ANOTACION.md.

Cada test es una sesión: la pregunta de cada parte es la línea del tutor y la transcripción fluida
(sin disfluencias, con los errores del hablante) es el turno del estudiante. El gold sale de ERRANT
entre la transcripción fluida y la corregida de S&I. S&I corrige todo, así que cada edición queda
como nivel «e» (error): no distingue lo que cambia el significado (RNF-06).

La licencia de S&I prohíbe redistribuir el corpus o derivados: la salida va fuera del repositorio.
Uso: python sandi.py --raiz ~/modelos-habla/datos/speak-improve-2025/sandi-corpus-2025
"""

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from detectores import IGNORAR

# Sustituciones léxicas de ERRANT que cuentan como vocabulario. R:OTHER queda en gramática:
# en S&I suele ser una reescritura de varias palabras («is» -> «it's»).
VOCABULARIO = {"R:NOUN", "R:VERB", "R:ADJ", "R:ADV"}
IGNORAR_SEGMENTO = "IGNORE_TIME_SEGMENT_IN_SCORING"  # habla ininteligible o excluida por S&I

DERIVADOS = Path("~/modelos-habla/datos/speak-improve-2025/derivados").expanduser()


def leer_stm(ruta: Path) -> list[dict]:
    frases = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if linea.startswith(";;") or not linea.strip():
            continue
        fid, _, test, ini, _, resto = linea.split(None, 5)
        etiqueta, _, texto = resto.partition("> ")
        _, _, nivel, parte = etiqueta.lstrip("<").split(",")
        frases.append({"file": fid, "test": test, "start": float(ini), "level": nivel, "part": parte,
                       "text": texto.strip()})
    return frases


def preguntas(ruta: Path) -> dict[str, str]:
    return {f["File-id"]: json.loads(f["Question"])["text"] for f in json.loads(ruta.read_text())["files"]}


def ediciones(nlp, original: str, corregida: str) -> list[dict]:
    """Ediciones ERRANT como spans de caracteres sobre el original, con inserciones ancladas
    a la palabra vecina y las ediciones solapadas fusionadas."""
    o = nlp.parse(original, tokenise=True)
    c = nlp.parse(corregida, tokenise=True)
    spans = []
    for e in nlp.annotate(o, c):
        if e.type[2:].startswith(IGNORAR):
            continue
        os_, oe, cs, ce = e.o_start, e.o_end, e.c_start, e.c_end
        if os_ == oe:  # inserción: se cita la palabra anterior (o la siguiente al inicio)
            if os_ > 0:
                os_, cs = os_ - 1, cs - 1
            else:
                oe, ce = oe + 1, ce + 1
        if oe > len(o) or ce > len(c):
            continue
        spans.append([os_, oe, cs, ce, [e.type]])
    fusion = []
    for s in sorted(spans):
        if fusion and s[0] < fusion[-1][1]:
            f = fusion[-1]
            f[1], f[2], f[3] = max(f[1], s[1]), min(f[2], s[2]), max(f[3], s[3])
            f[4] += s[4]
        else:
            fusion.append(s)
    res = []
    for os_, oe, cs, ce, tipos in fusion:
        a, b = o[os_].idx, o[oe - 1].idx + len(o[oe - 1].text)
        corr = corregida[c[cs].idx:c[ce - 1].idx + len(c[ce - 1].text)] if ce > cs else ""
        cat = "v" if all(t in VOCABULARIO for t in tipos) else "g"
        res.append({"start": a, "end": b, "correction": corr or "(omitir)", "cat": cat, "types": tipos})
    return res


def marcar(texto: str, eds: list[dict]) -> str:
    out, pos = "", 0
    for e in eds:
        out += texto[pos:e["start"]]
        out += f"[[{texto[e['start']:e['end']]} -> {e['correction']} | {e['cat']} e | {' '.join(e['types'])}]]"
        pos = e["end"]
    return out + texto[pos:]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raiz", required=True, help="carpeta sandi-corpus-2025")
    p.add_argument("--split", default="dev")
    p.add_argument("--niveles", default="A2,B1")
    p.add_argument("--n", type=int, default=50, help="tests en la muestra")
    p.add_argument("--semilla", type=int, default=2025)
    p.add_argument("--salida", type=Path)
    args = p.parse_args()

    import errant
    nlp = errant.load("en")
    ref = Path(args.raiz).expanduser() / "reference-materials"
    fluida = leer_stm(ref / f"stms/{args.split}-fluent.stm")
    corregida = leer_stm(ref / f"stms/{args.split}-gec.stm")
    assert [(f["file"], f["start"]) for f in fluida] == [(f["file"], f["start"]) for f in corregida]
    qs = preguntas(ref / f"annotations/{args.split}-trans-ref.json")

    tests = defaultdict(lambda: defaultdict(list))
    for f, g in zip(fluida, corregida):
        if f["text"] == IGNORAR_SEGMENTO:
            continue
        assert IGNORAR_SEGMENTO not in f["text"] + g["text"], f["file"]
        tests[f["test"]][f["file"]].append((f, g["text"]))
    niveles = args.niveles.split(",")
    elegibles = sorted(t for t, fs in tests.items() if next(iter(fs.values()))[0][0]["level"] in niveles)
    muestra = sorted(random.Random(args.semilla).sample(elegibles, min(args.n, len(elegibles))))

    lineas = [f"# Derivado de Speak & Improve Corpus 2025 ({args.split}); no redistribuir.",
              f"# sandi.py --split {args.split} --niveles {args.niveles} --n {args.n} --semilla {args.semilla}"]
    audio = {}  # turn_id (como lo numera corpus.cargar) -> file-id del audio de S&I
    for test in muestra:
        archivos = tests[test]
        nivel = next(iter(archivos.values()))[0][0]["level"]
        lineas.append(f"## {test} | {nivel} | sandi")
        for n, fid in enumerate(sorted(archivos, key=lambda k: (archivos[k][0][0]["part"], k))):
            frases = sorted(archivos[fid], key=lambda x: x[0]["start"])
            lineas.append(f"T: {qs.get(fid, '').strip() or '(sin pregunta)'}")
            lineas.append("S: " + " ".join(marcar(f["text"], ediciones(nlp, f["text"], g)) for f, g in frases))
            audio[f"{test}-t{2 * n + 2}"] = fid
    salida = args.salida or DERIVADOS / f"sandi-{args.split}-{args.niveles.replace(',', '')}-{args.n}.txt"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    salida.with_suffix(".audio.json").write_text(json.dumps(audio, indent=1))
    print(f"{len(muestra)} tests -> {salida}")


if __name__ == "__main__":
    main()
