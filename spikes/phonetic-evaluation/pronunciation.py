"""Referencias alternativas y segmentos IPA; comparación informativa, no diagnóstico.

Conserva la IPA nativa. Las equivalencias son las del inventario inglés v2,
con africadas expandidas de forma simétrica (auditoría v3). Una variante del
léxico es una posibilidad, no una confirmación de la intención del hablante.
"""

import json
from pathlib import Path
import re
import unicodedata

from phonetics import PHONE_IPA, edit_alignment
from recognition import normalized_atoms


VERSION = "ipa-variants-v3"
LEXICON = json.loads(Path(__file__).with_name("reference-variants.json").read_text())["entries"]
SYMBOLS = sorted({s for variants in PHONE_IPA.values() for s in variants} | {"ɝ"}, key=len, reverse=True)
AFFRICATES = {"CH": ["T", "SH"], "JH": ["D", "ZH"]}
FILLER = re.compile(r"(?:h?m{2,}|h+m+|u+h+|u+m+|a+h+|e+r+m*|e+h+)", re.IGNORECASE)


def is_filler(word):
    return FILLER.fullmatch(word.strip(" .,!?;:\"'…—–()[]")) is not None


def excluded(observed):
    """Conserva la señal de una muletilla sin compararla con una palabra inglesa."""
    return {"heard": "".join(observed), "expected": None, "differences": None, "segments": None,
            "reference_segments": None,
            "reference_variants": [], "reference_source": None, "comparison_status": "excluded",
            "comparison_version": VERSION}


def symbols(ipa):
    """Tokeniza sin borrar desconocidos ni separar un diacrítico de su base."""
    result = []
    while ipa:
        if ipa[0] in "| ˈˌ\n\t":
            ipa = ipa[1:]
            continue
        token = next((s for s in SYMBOLS if ipa.startswith(s)), ipa[0])
        ipa = ipa[len(token):]
        while ipa and (unicodedata.combining(ipa[0]) or ipa[0] == "ʰ"):
            token += ipa[0]
            ipa = ipa[1:]
        result.append(token)
    return result


def atoms(tokens):
    values, owners = [], []
    for i, token in enumerate(tokens):
        for atom in normalized_atoms([token.replace("͡", "").replace("͜", "")]):
            expanded = AFFRICATES.get(atom, [atom])
            values.extend(expanded)
            owners.extend([i] * len(expanded))
    return values, owners


def lexical_variants(word):
    entries = LEXICON.get(word.lower().strip(".,!?;:\""), [])
    return ["".join("ə" if phone == "AH0" else PHONE_IPA[re.sub(r"[012]$", "", phone)][0] for phone in entry)
            for entry in entries]


def reference_segments(ipa, tokens, marked, extras, observed):
    """Proyecta diferencias sobre la referencia; las inserciones no inventan IPA esperada."""
    segments, cursor = [], 0
    for i in range(len(tokens) + 1):
        if i in extras:
            segments.append({"text": "", "differs": True,
                             "extra_heard": "".join(observed[j] for j in sorted(extras[i]))})
        if i < len(tokens):
            end = ipa.index(tokens[i], cursor) + len(tokens[i])
            text = ipa[cursor:end]
            if i == len(tokens) - 1:
                text += ipa[end:]
            segments.append({"text": text, "differs": i in marked, "extra_heard": None})
            cursor = end
    return segments


def compare(observed, references):
    """Elige la referencia más cercana y localiza ediciones; nunca emite acierto/error.

    `references` contiene IPA y fuente. La lista se construye antes de mirar el
    audio. La distancia es entre átomos normalizados, no confianza acústica.
    Los segmentos vacíos localizan ausencias de reconocimiento, no omisiones
    demostradas del estudiante. La concatenación de `text` conserva el APR.
    """
    heard = "".join(observed)
    observed_atoms, owners = atoms(observed)
    candidates = []
    for reference in references:
        tokens = symbols(reference["ipa"])
        expected, expected_owners = atoms(tokens)
        if expected and not any(a.startswith("IPA:") for a in expected):
            alignment = edit_alignment(expected, observed_atoms, return_positions=True)
            candidates.append((alignment[2], reference, tokens, expected, expected_owners, alignment))
    unavailable = {"heard": heard, "expected": references[0]["ipa"] if references else None,
                   "differences": None, "comparison_status": "unavailable", "segments": None,
                   "reference_segments": None,
                   "reference_source": references[0]["source"] if references else None,
                   "reference_variants": list(dict.fromkeys(r["ipa"] for r in references)),
                   "comparison_version": VERSION}
    if not candidates or not observed_atoms or any(a.startswith("IPA:") for a in observed_atoms):
        return unavailable
    distance, selected, tokens, expected, expected_owners, alignment = min(candidates, key=lambda r: r[0])
    aligned, _, _, positions = alignment
    marked, missing, used, reference_marked = set(), {}, set(), set()
    for i, position in enumerate(positions):
        if position is None:
            # Posición entre tokens observados. No se desplaza el fonema hacia otra palabra.
            following = next((p for p in positions[i + 1:] if p is not None), len(observed_atoms))
            slot = owners[following] if following < len(owners) else len(observed)
            missing.setdefault(slot, set()).add(expected_owners[i])
            reference_marked.add(expected_owners[i])
        else:
            used.add(position)
            if aligned[i] != expected[i]:
                marked.add(owners[position])
                reference_marked.add(expected_owners[i])
    extras = {}
    for position in range(len(observed_atoms)):
        if position in used:
            continue
        marked.add(owners[position])
        following = next((i for i, p in enumerate(positions) if p is not None and p > position), None)
        slot = expected_owners[following] if following is not None else len(tokens)
        extras.setdefault(slot, set()).add(owners[position])
    segments = []
    for i in range(len(observed) + 1):
        if i in missing:
            segments.append({"text": "", "differs": True,
                             "missing_reference": "".join(tokens[j] for j in sorted(missing[i]))})
        if i < len(observed):
            segments.append({"text": observed[i], "differs": i in marked, "missing_reference": None})
    return {**unavailable, "expected": selected["ipa"], "differences": distance,
            "comparison_status": ("variant" if selected["source"] == "cmudict-1.1.3" else "match")
            if distance == 0 else "difference", "reference_source": selected["source"], "segments": segments,
            "reference_segments": reference_segments(selected["ipa"], tokens, reference_marked, extras, observed)}
