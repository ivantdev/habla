"""Lee el corpus anotado en línea (GUIA-ANOTACION.md) y devuelve sesiones con turnos y gold."""

import re
import sys
from pathlib import Path

MARCA = re.compile(r"\[\[(.+?)\]\]")
CATEGORIAS = {"g": "grammar", "v": "vocabulary"}
NIVELES = {"c": "comprension", "e": "error", "a": "aceptable"}


def parsear_linea(linea: str, turn_id: str) -> tuple[str, list[dict]]:
    """Quita las marcas y devuelve el texto dicho y sus anotaciones con offsets."""
    texto, gold, pos = "", [], 0
    for m in MARCA.finditer(linea):
        texto += linea[pos:m.start()]
        partes = [p.strip() for p in m.group(1).split("|")]
        if len(partes) < 2:
            raise ValueError(f"{turn_id}: marca sin categoría: {m.group(0)}")
        dicho, _, correccion = (s.strip() for s in partes[0].partition("->"))
        cat, nivel = partes[1].split()
        if cat not in CATEGORIAS or nivel not in NIVELES:
            raise ValueError(f"{turn_id}: categoría o nivel desconocido: {m.group(0)}")
        if (nivel == "a") == bool(correccion):
            raise ValueError(f"{turn_id}: solo los errores llevan corrección: {m.group(0)}")
        gold.append({
            "turn_id": turn_id, "start": len(texto), "end": len(texto) + len(dicho), "quote": dicho,
            "correction": correccion or None, "category": CATEGORIAS[cat], "tier": NIVELES[nivel],
            "note": partes[2] if len(partes) > 2 else None,
        })
        texto += dicho
        pos = m.end()
    texto += linea[pos:]
    if "[[" in texto or "]]" in texto:
        raise ValueError(f"{turn_id}: marca mal cerrada")
    return texto, gold


def cargar(ruta: str | Path) -> list[dict]:
    sesiones = []
    for n, linea in enumerate(Path(ruta).read_text(encoding="utf-8").splitlines(), 1):
        linea = linea.strip()
        if linea.startswith("## "):
            sid, nivel, tema = (s.strip() for s in linea[3:].split("|"))
            sesiones.append({"id": sid, "level": nivel, "topic": tema, "turns": [], "gold": []})
            continue
        if not linea or linea.startswith("#"):
            continue
        hablante = {"T:": "tutor", "S:": "student"}.get(linea[:2])
        if hablante is None or not sesiones:
            raise ValueError(f"línea {n}: se esperaba 'T:', 'S:' o una cabecera de sesión")
        sesion = sesiones[-1]
        turn_id = f"{sesion['id']}-t{len(sesion['turns']) + 1}"
        texto, gold = parsear_linea(linea[2:].strip(), turn_id)
        if hablante == "tutor" and gold:
            raise ValueError(f"línea {n}: el tutor no se anota")
        sesion["turns"].append({"id": turn_id, "speaker": hablante, "status": "final", "text": texto})
        sesion["gold"].extend(gold)
    return sesiones


def resumen(sesiones: list[dict]) -> dict:
    gold = [g for s in sesiones for g in s["gold"]]
    estudiante = [t for s in sesiones for t in s["turns"] if t["speaker"] == "student"]
    con_error = {g["turn_id"] for g in gold if g["tier"] != "aceptable"}
    cuenta = {}
    for g in gold:
        clave = f"{g['category']}/{g['tier']}"
        cuenta[clave] = cuenta.get(clave, 0) + 1
    return {"sesiones": len(sesiones), "turnos_estudiante": len(estudiante),
            "turnos_limpios": len(estudiante) - len(con_error), **dict(sorted(cuenta.items()))}


if __name__ == "__main__":
    print(resumen(cargar(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "corpus/sintetico.txt")))
