from comun import categorias, filtrar
from corpus import cargar, parsear_linea
from evaluar import emparejar, metricas


def sesion():
    texto, gold = parsear_linea(
        "Yesterday I [[go -> went | g e]] to the beach and I'm [[gonna | g a]] go again.", "s-t2")
    return {
        "id": "s", "level": "B1", "topic": "weekend", "gold": gold,
        "turns": [
            {"id": "s-t1", "speaker": "tutor", "status": "final", "text": "What did you do yesterday?"},
            {"id": "s-t2", "speaker": "student", "status": "final", "text": texto},
            {"id": "s-t3", "speaker": "student", "status": "final", "text": "It was nice."},
        ],
    }


def obs(turn_id, quote, category="grammar"):
    return {"turn_id": turn_id, "quote": quote, "category": category, "explanation_es": "Usa el pasado: went."}


def test_parser_quita_marcas_y_conserva_offsets():
    s = sesion()
    texto = s["turns"][1]["text"]
    assert texto == "Yesterday I go to the beach and I'm gonna go again."
    assert [texto[g["start"]:g["end"]] for g in s["gold"]] == ["go", "gonna"]
    assert s["gold"][0]["correction"] == "went" and s["gold"][1]["tier"] == "aceptable"


def test_barrera_cita_inventada_tutor_y_exacta():
    s = sesion()
    validas, rechazadas = filtrar([
        obs("s-t2", "I go to the beach"),        # exacta
        obs("s-t2", "I goed to the beach"),      # inventada
        obs("s-t1", "What did you do"),          # del tutor
        obs("s-t9", "go"),                       # turno inexistente
        obs("s-t2", "go", category="pronunciation"),
    ], s["turns"])
    assert [o["quote"] for o in validas] == ["I go to the beach"]
    assert [o["rechazo"] for o in rechazadas] == ["cita_inexistente", "turno", "turno", "categoria"]


def test_reparacion_solo_de_diferencias_triviales():
    s = sesion()
    validas, rechazadas = filtrar([obs("s-t2", "yesterday i GO."), obs("s-t2", "I goes")], s["turns"])
    assert validas[0]["quote"] == "Yesterday I go" and validas[0]["quote_reparada"]
    assert rechazadas[0]["rechazo"] == "cita_inexistente"
    assert filtrar([obs("s-t2", "yesterday i GO.")], s["turns"], reparar=False)[0] == []


def test_estados_de_categoria():
    s = sesion()
    validas, _ = filtrar([obs("s-t2", "go to")], s["turns"])
    cats = categorias(validas, s["turns"])
    assert cats["grammar"]["status"] == "observations"
    assert cats["vocabulary"]["status"] == "no_supported_observations"
    assert categorias([], s["turns"][:1])["grammar"]["status"] == "not_evaluated"


def test_emparejamiento_y_metricas():
    s = sesion()
    validas, rechazadas = filtrar([
        obs("s-t2", "I go to"),                 # duplicado: la cita más corta gana el error
        obs("s-t2", "go", "vocabulary"),        # tp con categoría equivocada
        obs("s-t2", "gonna"),                   # variación aceptable
        obs("s-t3", "It was nice"),             # turno limpio
        obs("s-t2", "I went"),                  # inventada
    ], s["turns"])
    em = emparejar(s, validas)
    assert [o["resultado"] for o in em] == ["duplicado", "tp", "aceptable", "fp"]
    m = metricas([s], em, rechazadas)
    assert m["emitidas"] == 5 and m["validez_estructural"] == 0.8
    assert m["precision"] == 0.25 and m["recall"] == 1.0
    assert m["categoria_correcta_en_tp"] == 0.0 and m["aceptables_senalados"] == "1/1"
    assert m["fp_en_turnos_limpios"] == 1


def test_corpus_sintetico_carga():
    sesiones = cargar("corpus/sintetico.txt")
    for s in sesiones:
        textos = {t["id"]: t["text"] for t in s["turns"]}
        for g in s["gold"]:
            assert textos[g["turn_id"]][g["start"]:g["end"]] == g["quote"]


def test_cita_que_cubre_error_y_trampa_cuenta_como_acierto():
    texto, gold = parsear_linea("She [[cook -> cooked | g e]] [[arepas | v a]] for us.", "s-t1")
    s = {"id": "s", "gold": gold, "turns": [{"id": "s-t1", "speaker": "student", "status": "final", "text": texto}]}
    validas, _ = filtrar([obs("s-t1", "She cook arepas")], s["turns"])
    assert [o["resultado"] for o in emparejar(s, validas)] == ["tp"]


def test_etiquetar_hoja_conserva_niveles_y_reanuda(tmp_path):
    import csv
    from etiquetar_hoja import etiquetar
    hoja = tmp_path / "x.hoja.tsv"
    hoja.write_text("id\tcefr\tpregunta\tfragmento\ttipo_errant\tnivel\tnota\n"
                    "t1:0\tB1\tQ?\ta [go → went] b\tR:VERB:TENSE\t\t\n"
                    "t1:9\tB1\tQ?\ta [that → which] b\tR:DET\ta\tya revisada\n", encoding="utf-8")
    llamadas = []

    def falso(fila, cfg):
        llamadas.append(fila["id"])
        return {"nivel": "e", "explicacion_es": "Usa\n el pasado."}

    etiquetar(hoja, {}, falso)
    filas = list(csv.DictReader(hoja.open(encoding="utf-8"), delimiter="\t"))
    assert [f["nivel"] for f in filas] == ["e", "a"]  # no pisa lo que ya puso una persona
    assert [f["nivel_qwen"] for f in filas] == ["e", "e"]
    assert filas[0]["explicacion_es"] == "Usa el pasado."
    assert hoja.with_suffix(".vacia.tsv").exists()
    etiquetar(hoja, {}, falso)  # segunda corrida: no repite filas ya propuestas
    assert len(llamadas) == 2
