"""Corrección guiada por repetición (D-21): selección de temas, barrera de citas, repeticiones e informe."""

from uuid import uuid4

import pytest

from habla import correction as guide
from habla.contracts import CorrectionState, Practice, Status, Turn, utc_now
from habla.errors import PlatformError
from habla.fixtures import CATALOG
from habla.report_validation import validate_conversation_report


def turn(text, speaker="student", status="final"):
    return Turn(id=str(uuid4()), practice_id="p", sequence=0, speaker=speaker, text=text, status=status,
                start_ms=0, end_ms=0)


def observation(item, quote, correction, category="grammar", severity="error"):
    return {"turn_id": item.id, "quote": quote, "correction": correction, "category": category,
            "severity": severity, "explanation_es": "Explicación breve."}


def test_select_topics_applies_quote_barrier_and_groups_by_change():
    first = turn("Yesterday he do his homework and she do the dishes.")
    second = turn("I am agree with you, it is very funny.")
    tutor = turn("What did he do yesterday?", speaker="tutor")
    partial = turn("He go home", status="partial")
    topics = guide.select_topics([
        observation(first, "he do his homework", "he did his homework"),
        observation(first, "She do", "she did"),  # misma corrección (do → did): mismo tema, más corta
        observation(second, "I am agree", "I agree"),
        observation(second, "very funny", "a lot of fun", category="vocabulary", severity="comprension"),
        observation(second, "I invented this", "I made this up"),  # cita inexistente
        observation(tutor, "What did he do", "What did he do"),  # turno del tutor
        observation(partial, "He go", "He goes"),  # turno no final
        observation(first, "his homework", "his homework"),  # la corrección no cambia nada
        {**observation(second, "it is", "it's"), "explanation_es": " "},  # sin explicación
    ], [first, second, tutor, partial])
    assert [(t.category, t.student_quote, t.correction_en) for t in topics] == [
        ("vocabulary", "very funny", "a lot of fun"),  # dificulta la comprensión
        ("grammar", "she do", "she did"),  # dos ocurrencias; cita reparada al fragmento literal
        ("grammar", "I am agree", "I agree"),
    ]
    assert all(t.status == "pending" and t.attempts == 0 for t in topics)


def test_select_topics_spreads_ties_across_turns():
    first = turn("Yesterday he go to the market and buy many apple.")
    second = turn("She don't like vegetables.")
    third = turn("I am agree with you.")
    topics = guide.select_topics([
        observation(first, "he go", "he went"), observation(first, "and buy", "and bought"),
        observation(first, "many apple", "many apples"), observation(second, "She don't", "She doesn't"),
        observation(third, "I am agree", "I agree"),
    ], [first, second, third])
    assert [t.student_quote for t in topics] == ["he go", "She don't", "I am agree"]


def test_select_topics_keeps_at_most_three_and_reports_fewer():
    item = turn("He go to the work in the Monday by foot.")
    many = [observation(item, quote, fix) for quote, fix in [
        ("He go", "He goes"), ("to the work", "to work"), ("in the Monday", "on Monday"), ("by foot", "on foot"),
    ]]
    assert len(guide.select_topics(many, [item])) == 3
    assert len(guide.select_topics(many[:1], [item])) == 1
    assert guide.select_topics([], [item]) == []


@pytest.mark.parametrize("said,expected", [
    ("He does homework.", True),
    ("um, he does homework every day", True),
    ("HE DOES HOMEWORK!", True),
    ("I have 20 years", False),
    ("he do homework", False),
    ("he does", False),
])
def test_repetition_is_normalized_before_asking_the_model(said, expected):
    assert guide.repeated("he does homework", said) is expected
    assert guide.repeated("I have twenty years", "I have 20 years")


def test_contractions_are_left_to_the_model():
    # «does not» por «doesn't» no coincide al normalizar: lo decide check_repetition (LLM).
    assert not guide.repeated("She doesn't like", "She does not like")
    assert guide.repeated("She doesn't like", "she doesn’t like it")


def state(count=3):
    item = turn("He go there and she go here and they goes away.")
    topics = guide.select_topics([
        observation(item, "He go", "He goes"), observation(item, "they goes", "they go"),
        observation(item, "go there", "went there", category="vocabulary"),
    ][:count], [item])
    return CorrectionState(ready=True, active=None, topics=topics)


def test_attempts_success_retry_and_move_on_after_two_failures():
    current, speech = guide.advance(state())
    assert current.active == 0 and current.topics[0].status == "active"
    assert speech == [(f'You said: "{current.topics[0].student_quote}". Repeat with me:', False),
                      (current.topics[0].correction_en + ".", True)]

    current, speech = guide.attempt(current, "he goes", True, None, None)
    assert current.topics[0].status == "achieved" and current.active == 1
    assert speech[0] == ("Great, that's right!", False) and speech[-1][1] is True

    current, speech = guide.attempt(current, "they go no", False, "Say go, not goes.", None)
    assert current.active == 1 and current.topics[1].attempts == 1 and current.topics[1].status == "active"
    assert speech == [("Say go, not goes. Try again:", False), (current.topics[1].correction_en + ".", True)]

    current, speech = guide.attempt(current, "they goes", False, None, None)
    assert current.topics[1].status == "review" and current.topics[1].attempts == 2 and current.active == 2
    assert speech[:3] == [("Good try. Remember:", False), (current.topics[1].correction_en + ".", True),
                          ("Let's move on.", False)]

    current, speech = guide.attempt(current, "went there", True, None, None)
    assert current.active is None and speech[-1] == ("That's all for today. Great work!", False)
    assert [topic.status for topic in current.topics] == ["achieved", "review", "achieved"]


def test_intro_says_how_many_topics_and_handles_none():
    assert guide.intro(state(2).topics) == [("Now let's practice two things from our conversation.", False)]
    empty = CorrectionState(ready=True, active=None, topics=[])
    assert guide.advance(empty) == (empty, [])
    assert "anything to correct" in guide.intro([])[0][0]


def practice():
    return Practice(id="p", created_at=utc_now(), level="B1", topic_id="restaurant", duration_seconds=300,
                    status=Status.CORRECTION, state_version=3, catalog_version=CATALOG.version,
                    anchor_set_version=CATALOG.anchor_set_version)


def test_report_passes_the_publication_barrier_and_drops_invented_quotes():
    item = turn("He go there.")
    item = item.model_copy(update={"practice_id": "p"})
    current = state(1)
    topic = current.topics[0].model_copy(update={"turn_id": item.id, "status": "achieved"})
    payload = guide.report(practice(), [topic], evaluated=True)
    payload["categories"]["grammar"]["observations"].append(
        {**payload["categories"]["grammar"]["observations"][0], "id": "x", "student_quote": "invented"},
    )
    draft = validate_conversation_report(payload, practice(), [item])
    grammar = draft.report.categories.grammar
    assert [(o.student_quote, o.correction_en, o.repetition) for o in grammar.observations] == [
        ("He go", "He goes", "achieved"),
    ]
    assert draft.report.categories.vocabulary.status == "no_supported_observations"
    assert draft.report.categories.pronunciation.status == "not_evaluated" and draft.results == []
    with pytest.raises(PlatformError):
        validate_conversation_report({**payload, "practice_id": "other"}, practice(), [item])
