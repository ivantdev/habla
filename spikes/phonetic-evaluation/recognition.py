"""Comparación de reconocimiento libre en un inventario inglés común y explícito.

Distancia respecto a la referencia bajo el supuesto de lectura correcta. No es
confianza, detección GOP ni una medición independiente de la pronunciación.
"""

import numpy as np
import unicodedata

from phonetics import PHONE_IPA, edit_alignment
from xeus import DIPHTHONGS, GROUPS


SPECIAL = {"<pad>", "<s>", "</s>", "<blank>", "<sos>", "<eos>", "|", " "}
SYMBOL_ATOMS = {symbol: DIPHTHONGS.get(phone, [phone])
                for phone, symbols in PHONE_IPA.items() for symbol in symbols}
SYMBOL_ATOMS.update({symbol: [phone] for phone, symbols in GROUPS.items() for symbol in symbols})
SYMBOL_ATOMS["ɝ"] = ["ER"]
NORMALIZATION_VERSION = "english-atoms-v2-ignore-nasalization-aspiration"


def ctc_symbols(logits, vocab, blank_id=0):
    """Colapsa IDs antes de normalizar: conserva repeticiones separadas por blank."""
    inverse = {i: symbol for symbol, i in vocab.items()}
    ids = np.asarray(logits).argmax(axis=1)
    return [inverse[int(p)] for i, p in enumerate(ids)
            if p != blank_id and (i == 0 or p != ids[i - 1]) and inverse[int(p)] not in SPECIAL]


def comparison_symbol(symbol):
    # Comparación fonémica inglesa: nasalización/aspiración no se tratan como
    # contrastes independientes. La IPA original siempre se conserva aparte.
    return unicodedata.normalize("NFD", symbol).replace("\u0303", "").replace("ʰ", "")


def normalized_atoms(symbols):
    # Los símbolos no soportados se conservan, cada uno con su identidad: no se
    # borran ni se convierten todos en un mismo «other» que produzca coincidencias.
    return [atom for symbol in symbols for atom in SYMBOL_ATOMS.get(comparison_symbol(symbol), [f"IPA:{symbol}"])]


def compare_reference(expected_phones, observed_symbols):
    expected = [atom for phone in expected_phones for atom in DIPHTHONGS.get(phone, [phone])]
    observed = normalized_atoms(observed_symbols)
    aligned, inserted, distance = edit_alignment(expected, observed)
    deletions = sum(p is None for p in aligned)
    substitutions = sum(p is not None and p != q for q, p in zip(expected, aligned))
    return {"distance": distance, "reference_units": len(expected),
            "substitutions": substitutions, "deletions": deletions, "insertions": len(inserted),
            "distance_rate": distance / len(expected) if expected else None,
            "unit": "normalized_English_atoms_diphthongs_split",
            "normalization_version": NORMALIZATION_VERSION,
            "assumption": "reading_matches_intended_text; not calibrated confidence",
            "observed_unmapped_symbols": sorted(set(s for s in observed_symbols if comparison_symbol(s) not in SYMBOL_ATOMS))}
