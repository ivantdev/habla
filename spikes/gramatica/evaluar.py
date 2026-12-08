"""Compara observaciones válidas con el gold del corpus (METRICS §6, RT-06).

Emparejamiento: una observación casa con una anotación del mismo turno si sus fragmentos
se solapan; cada anotación se empareja como mucho una vez (mayor solapamiento primero).
- tp: casa con un error (nivel comprension o error).
- aceptable: casa con una variación aceptable → falso positivo.
- duplicado: solapa con un error ya emparejado → falso positivo.
- fp: no casa con nada. Puede ser un error real que el gold omitió: va a la lista de
  adjudicación y, si `adjudicados` lo confirma, cuenta como acierto adjudicado.
"""

from comun import CATEGORIAS, es_espanol

PALABRAS_NOTA = ("nota", "puntuación", "puntaje", "calificación", "/10", "aprobado", "reprobado")


def _span(texto: str, cita: str, golds: list[dict]) -> tuple[int, int]:
    """Ocurrencia de la cita; si hay varias, la que solapa con alguna anotación."""
    ocurrencias, i = [], texto.find(cita)
    while i >= 0:
        ocurrencias.append((i, i + len(cita)))
        i = texto.find(cita, i + 1)
    for a, b in ocurrencias:
        if any(a < g["end"] and g["start"] < b for g in golds):
            return a, b
    return ocurrencias[0]


def emparejar(sesion: dict, validas: list[dict]) -> list[dict]:
    textos = {t["id"]: t["text"] for t in sesion["turns"]}
    resultado = []
    for turn_id in dict.fromkeys(o["turn_id"] for o in validas):
        golds = [g for g in sesion["gold"] if g["turn_id"] == turn_id]
        preds = [o for o in validas if o["turn_id"] == turn_id]
        spans = [_span(textos[turn_id], o["quote"], golds) for o in preds]
        # Primero los errores sobre las trampas aceptables; luego mayor solapamiento y,
        # en empate, la cita más corta (más precisa).
        pares = sorted(
            (g["tier"] == "aceptable", -(min(b, g["end"]) - max(a, g["start"])), b - a, i, j)
            for i, (a, b) in enumerate(spans) for j, g in enumerate(golds)
            if a < g["end"] and g["start"] < b
        )
        asignado, usado = {}, set()
        for _, _, _, i, j in pares:
            if i not in asignado and j not in usado:
                asignado[i] = j
                usado.add(j)
        for i, obs in enumerate(preds):
            a, b = spans[i]
            if i in asignado:
                g = golds[asignado[i]]
                res = "aceptable" if g["tier"] == "aceptable" else "tp"
            else:
                g = next((golds[j] for _, _, _, k, j in pares if k == i), None)
                res = "duplicado" if g and g["tier"] != "aceptable" else "aceptable" if g else "fp"
            resultado.append({**obs, "start": a, "end": b, "resultado": res, "gold": g})
    return resultado


def metricas(sesiones: list[dict], emparejadas: list[dict], rechazadas: list[dict],
             adjudicados: set[tuple[str, str]] = frozenset()) -> dict:
    gold = [g for s in sesiones for g in s["gold"]]
    errores = [g for g in gold if g["tier"] != "aceptable"]
    aceptables = [g for g in gold if g["tier"] == "aceptable"]
    con_error = {g["turn_id"] for g in errores}
    tps = [o for o in emparejadas if o["resultado"] == "tp"]
    hallados = {id(o["gold"]) for o in tps}
    emitidas = len(emparejadas) + len(rechazadas)

    def div(a, b):
        return round(a / b, 3) if b else None

    m = {
        "emitidas": emitidas,
        "validez_estructural": div(len(emparejadas), emitidas),
        "rechazos": {r: sum(o["rechazo"] == r for o in rechazadas) for r in sorted({o["rechazo"] for o in rechazadas})},
        "citas_reparadas": sum(bool(o.get("quote_reparada")) for o in emparejadas),
        "validas": len(emparejadas),
        "tp": len(tps),
        "fp_aceptable": sum(o["resultado"] == "aceptable" for o in emparejadas),
        "fp_duplicado": sum(o["resultado"] == "duplicado" for o in emparejadas),
        "fp_sin_gold": sum(o["resultado"] == "fp" for o in emparejadas),
        "fp_en_turnos_limpios": sum(o["resultado"] != "tp" and o["turn_id"] not in con_error for o in emparejadas),
        "adjudicados_validos": sum(o["resultado"] == "fp" and (o["turn_id"], o["quote"]) in adjudicados for o in emparejadas),
        "precision": div(len(tps), len(emparejadas)),
        "recall": div(len(hallados), len(errores)),
        "recall_comprension": div(sum(id(g) in hallados for g in errores if g["tier"] == "comprension"),
                                  sum(g["tier"] == "comprension" for g in errores)),
        "aceptables_senalados": f"{len({id(o['gold']) for o in emparejadas if o['resultado'] == 'aceptable'})}/{len(aceptables)}",
        "palabras_por_cita_tp": div(sum(len(o["quote"].split()) for o in tps), len(tps)),
        "palabras_por_cita_gold": div(sum(len(o["gold"]["quote"].split()) for o in tps), len(tps)),
        "categoria_correcta_en_tp": div(sum(o["category"] == o["gold"]["category"] for o in tps), len(tps)),
        "explicacion_en_espanol": div(sum(es_espanol(o.get("explanation_es", "")) for o in emparejadas), len(emparejadas)),
        "explicacion_con_nota": sum(any(p in o.get("explanation_es", "").lower() for p in PALABRAS_NOTA) for o in emparejadas),
    }
    m["precision_adjudicada"] = div(len(tps) + m["adjudicados_validos"], len(emparejadas))
    for cat in CATEGORIAS:
        emitidas_cat = [o for o in emparejadas if o["category"] == cat]
        errores_cat = [g for g in errores if g["category"] == cat]
        m[f"precision_{cat}"] = div(sum(o["resultado"] == "tp" for o in emitidas_cat), len(emitidas_cat))
        m[f"recall_{cat}"] = div(sum(id(g) in hallados for g in errores_cat), len(errores_cat))
    return m
