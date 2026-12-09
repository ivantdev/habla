"""Corrección guiada por repetición del MVP (D-21): elige 3 temas, comprueba repeticiones y arma el informe.

La barrera de citas y la reparación de diferencias triviales vienen de spikes/gramatica/comun.py
(`reparar_cita`, `validar`), que a su vez replica `report_validation.validate_draft`.
"""

from difflib import SequenceMatcher
import re
from uuid import NAMESPACE_URL, uuid5

from .contracts import (
    Categories, Category, CorrectionState, CorrectionTopic, Observation, Practice, Report, Turn, utc_now,
)


TOPICS = 3
# Presentación fija del tutor al empezar (D-21); después Gemma hace la primera pregunta.
INTRO = [
    "Hi! I'm your English practice partner.",
    "This is a safe space to practice: there is no grade, and mistakes are welcome.",
    "Just relax and speak as well as you can.",
    "At the end of our conversation, we will review a few grammar and vocabulary points together.",
    "Before we start, what's your name? Tell me a little about yourself.",
]
# Frase del tutor si el LLM no devuelve ninguna (respuesta vacía o solo emojis o markdown).
FALLBACK = {
    "conversation": "That's interesting. Can you tell me more?",
    "closing": "Thank you, today's conversation is complete. Now let's move on to a short grammar and "
               "vocabulary correction.",
}
ATTEMPTS = 2
EVALUATOR_VERSION = "mvp-d21-v1"
FILLERS = {"um", "uh", "er", "erm", "ah", "eh", "hmm", "mm", "oh"}
NUMBERS = {
    "0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six",
    "7": "seven", "8": "eight", "9": "nine", "10": "ten", "11": "eleven", "12": "twelve", "20": "twenty",
}
LIMITATIONS = [
    "La pronunciación no se evaluó: la fonética de cada turno muestra lo que oye el reconocedor y no es una nota.",
    "Las observaciones salen de la transcripción automática y pueden omitir errores o incluir falsos positivos.",
]


# ---- Barrera de citas (copiada de spikes/gramatica/comun.py) ----

def _normal(text: str) -> tuple[str, list[int]]:
    """Minúsculas, comillas rectas y espacios simples; devuelve también el mapa a offsets originales."""
    output, mapping = [], []
    for index, char in enumerate(text):
        char = {"’": "'", "‘": "'", "“": '"', "”": '"'}.get(char, char).lower()
        if char.isspace():
            if output and output[-1] == " ":
                continue
            char = " "
        output.append(char)
        mapping.append(index)
    return "".join(output), mapping


def repair_quote(quote: str, text: str) -> str:
    """Si la cita difiere solo en mayúsculas, comillas, espacios o puntuación de los bordes, devuelve el fragmento
    literal del turno. No inventa texto: si no aparece, la deja igual."""
    quote = quote.strip()
    if not quote or quote in text:
        return quote
    norm, mapping = _normal(text)
    wanted = _normal(quote.strip(" .,!?;:\"'"))[0].strip()
    index = norm.find(wanted) if wanted else -1
    if index < 0:
        return quote
    return text[mapping[index]:mapping[index + len(wanted) - 1] + 1]


def student_texts(turns: list[Turn]) -> dict[str, str]:
    return {turn.id: turn.text for turn in turns if turn.speaker == "student" and turn.status == "final" and turn.text.strip()}


# ---- Selección de los 3 temas ----

def words(text: str) -> list[str]:
    """Minúsculas, sin puntuación ni muletillas, números en letras y comillas rectas."""
    text = text.lower().replace("’", "'").replace("‘", "'")
    tokens = re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text)
    return [NUMBERS.get(token, token) for token in tokens if token not in FILLERS]


def change(quote: str, correction: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Palabras que la corrección quita y añade. Dos errores con el mismo cambio son el mismo tema."""
    left, right = words(quote), words(correction)
    removed, added = [], []
    for tag, i1, i2, j1, j2 in SequenceMatcher(a=left, b=right, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += left[i1:i2]
            added += right[j1:j2]
    return tuple(removed), tuple(added)


def select_topics(observations: list[dict], turns: list[Turn]) -> list[CorrectionTopic]:
    """Elige hasta 3 temas para repetir (resuelve el pendiente de D-20 sobre cómo acotar el informe).

    1. Barrera de citas: la cita debe aparecer literal en un turno final del estudiante (se reparan diferencias
       triviales) y la corrección debe cambiar alguna palabra.
    2. Tema = categoría + palabras que cambian (`change`): «he do» y «she do» con «do → does» son un tema.
    3. Orden: primero los que dificultan la comprensión, luego los más frecuentes, luego los de un turno que aún
       no tiene tema (para repartir la práctica), luego los que se repiten en una frase corta (≤ 8 palabras) y,
       a igualdad, el primero en aparecer.
    4. De cada tema se usa la ocurrencia con la corrección más corta, que es la más fácil de repetir.
    """
    texts = student_texts(turns)
    groups: dict[tuple, list[tuple[int, dict]]] = {}
    for order, item in enumerate(observations):
        text = texts.get(item.get("turn_id"))
        if text is None or item.get("category") not in ("grammar", "vocabulary"):
            continue
        quote = repair_quote(item.get("quote") or "", text)
        correction = (item.get("correction") or "").strip().strip('"')
        explanation = (item.get("explanation_es") or "").strip()
        if not quote or quote not in text or not explanation or not words(correction):
            continue
        key = change(quote, correction)
        if not any(key):
            continue
        groups.setdefault((item["category"], key), []).append((order, {**item, "quote": quote, "correction": correction}))

    def rank(entry, used: set[str]):
        items = entry[1]
        serious = any(item.get("severity") == "comprension" for _, item in items)
        short = min(len(words(item["correction"])) for _, item in items) <= 8
        repeated_turn = all(item["turn_id"] in used for _, item in items)
        return (not serious, -len(items), repeated_turn, not short, items[0][0])

    chosen, used, pool = [], set(), list(groups.items())
    while pool and len(chosen) < TOPICS:
        entry = min(pool, key=lambda candidate: rank(candidate, used))
        pool.remove(entry)
        (category, _), items = entry
        _, item = min(items, key=lambda pair: (len(words(pair[1]["correction"])), pair[0]))
        used.add(item["turn_id"])
        chosen.append(CorrectionTopic(
            id=str(uuid5(NAMESPACE_URL, f"{item['turn_id']}/{item['quote']}/{item['correction']}")),
            category=category, turn_id=item["turn_id"], student_quote=item["quote"],
            correction_en=item["correction"], explanation_es=item["explanation_es"].strip(),
            status="pending", attempts=0,
        ))
    return chosen


# ---- Comprobación de la repetición ----

def repeated(expected: str, said: str) -> bool:
    """Acierto exacto tras normalizar: la forma correcta aparece seguida dentro de lo que dijo el estudiante."""
    target, heard = words(expected), words(said)
    return bool(target) and any(heard[i:i + len(target)] == target for i in range(len(heard) - len(target) + 1))


# ---- Frases del tutor (plantillas deterministas en inglés) ----

Speech = list[tuple[str, bool]]  # (texto, lento)
COUNT = {1: "one thing", 2: "two things", 3: "three things"}


def intro(topics: list[CorrectionTopic]) -> Speech:
    if not topics:
        return [("I didn't find anything to correct today. Great work!", False)]
    return [(f"Now let's practice {COUNT[len(topics)]} from our conversation.", False)]


def model(topic: CorrectionTopic) -> tuple[str, bool]:
    """La forma correcta, dicha despacio y como frase completa."""
    return topic.correction_en.rstrip(".!?") + ".", True


def prompt(topic: CorrectionTopic) -> Speech:
    return [(f'You said: "{topic.student_quote}". Repeat with me:', False), model(topic)]


def success() -> Speech:
    return [("Great, that's right!", False)]


def retry(topic: CorrectionTopic, hint: str | None) -> Speech:
    lead = f"{hint.strip()} Try again:" if hint and hint.strip() else "Almost. Try again:"
    return [(lead, False), model(topic)]


def move_on(topic: CorrectionTopic) -> Speech:
    return [("Good try. Remember:", False), model(topic), ("Let's move on.", False)]


def farewell() -> Speech:
    return [("That's all for today. Great work!", False)]


def advance(state: CorrectionState) -> tuple[CorrectionState, Speech]:
    """Activa el siguiente tema pendiente y devuelve lo que dice el tutor; sin temas pendientes, la despedida."""
    topics = list(state.topics)
    for index, topic in enumerate(topics):
        if topic.status == "pending":
            topics[index] = topic.model_copy(update={"status": "active"})
            return CorrectionState(ready=True, active=index, topics=topics), prompt(topics[index])
    return CorrectionState(ready=True, active=None, topics=topics), farewell() if topics else []


def attempt(state: CorrectionState, said: str, correct: bool, hint: str | None, phonetics) -> tuple[CorrectionState, Speech]:
    """Registra un intento sobre el tema activo y devuelve el nuevo estado y la respuesta del tutor."""
    topics = list(state.topics)
    topic = topics[state.active]
    tries = topic.attempts + 1
    if correct or tries >= ATTEMPTS:
        status = "achieved" if correct else "review"
        topics[state.active] = topic.model_copy(update={
            "status": status, "attempts": tries, "last_attempt": said, "hint_en": None if correct else hint,
            "phonetics": phonetics,
        })
        following, speech = advance(CorrectionState(ready=True, active=None, topics=topics))
        return following, (success() if correct else move_on(topic)) + speech
    topics[state.active] = topic.model_copy(update={
        "attempts": tries, "last_attempt": said, "hint_en": hint, "phonetics": phonetics,
    })
    return CorrectionState(ready=True, active=state.active, topics=topics), retry(topic, hint)


# ---- Informe ----

def report(practice: Practice, topics: list[CorrectionTopic], evaluated: bool) -> dict:
    """Informe C-06 con los temas trabajados. La barrera de publicación lo valida otra vez."""
    categories = {}
    for name in ("grammar", "vocabulary"):
        observations = [
            Observation(
                id=topic.id, category=name, explanation_es=topic.explanation_es, evidence_refs=[topic.turn_id],
                student_quote=topic.student_quote, turn_id=topic.turn_id, correction_en=topic.correction_en,
                repetition="achieved" if topic.status == "achieved" else "review",
            )
            for topic in topics if topic.category == name
        ]
        status = "observations" if observations else "no_supported_observations" if evaluated else "not_evaluated"
        categories[name] = Category(status=status, observations=observations)
    return Report(
        id=str(uuid5(NAMESPACE_URL, f"{practice.id}/report")), practice_id=practice.id, language="es",
        created_at=utc_now(), schema_version="1", evaluator_version=EVALUATOR_VERSION,
        anchor_set_version=practice.anchor_set_version,
        categories=Categories(
            pronunciation=Category(status="not_evaluated", observations=[]), **categories,
        ),
        limitations=LIMITATIONS, anchor_summary=[],
    ).model_dump(mode="json")
