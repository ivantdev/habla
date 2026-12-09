"""Comprueba referencias y segmentación sin cargar modelos ni utilizar GPU."""

import unittest
from unittest.mock import Mock, patch

import numpy as np

from servicio import comparar, comparar_palabras, referencias_contextuales
from pronunciation import is_filler


class ContextTest(unittest.TestCase):
    def test_fillers_are_excluded_without_hiding_words(self):
        for word in ["Hmm,", "mmm", "MM…", "ah!", "uh,", "umm", "erm"]:
            self.assertTrue(is_filler(word), word)
            row = comparar(["☃"], word)
            self.assertEqual(row["comparison_status"], "excluded")
            self.assertEqual(row["heard"], "☃")
            self.assertIsNone(row["differences"])
            self.assertIsNone(row["expected"])
            self.assertIsNone(row["reference_segments"])
        for word in ["a", "am", "arm", "humming", "human", "hum", "hard"]:
            self.assertFalse(is_filler(word), word)

    def test_filler_keeps_its_position_without_comparison(self):
        model = Mock()
        model.fon_vocab = {"<pad>": 0, "m": 1, "ɑː": 2}
        model.fon_blank = 0
        model.logits.return_value = np.eye(3)[[1, 2]]
        with patch("servicio.ipa_esperada", return_value=("ɑː", ["AA"])) as reference, \
                patch("servicio.referencias_contextuales", return_value=None):
            rows = comparar_palabras(model, np.zeros(1600), [
                {"text": "Hmm,", "start": 0, "end": .02}, {"text": "hard", "start": .02, "end": .04},
            ])
        reference.assert_called_once_with("hard")
        self.assertEqual([r["word"] for r in rows], ["Hmm,", "hard"])
        self.assertEqual(rows[0]["comparison_status"], "excluded")
        self.assertIsNone(rows[0]["differences"])
        self.assertEqual(rows[1]["comparison_status"], "match")

    def test_context_preserves_word_ownership(self):
        with patch("servicio.referencia_espeak", return_value="aɪ h|æ|v ə ɹ|ɛ|d æ|p|əl\n"):
            result = referencias_contextuales(["i", "have", "a", "red", "apple"],
                                              ["aɪ", "hæv", "eɪ", "ɹɛd", "æpəl"])
        self.assertEqual(result, ["aɪ", "hæv", "ə", "ɹɛd", "æpəl"])

    def test_merged_words_and_misaligned_groups_reject_context(self):
        with patch("servicio.referencia_espeak", return_value="aɪ|ɐ|m t|w|ɛ|n|t|i\n"):
            self.assertIsNone(referencias_contextuales(["i", "am", "twenty"], ["aɪ", "æm", "twɛnti"]))
        with patch("servicio.referencia_espeak", return_value="k|æ|t aɪ\n"):
            self.assertIsNone(referencias_contextuales(["i", "cat"], ["aɪ", "kæt"]))

    def test_one_audio_inference_preserves_words_and_native_ipa(self):
        model = Mock()
        model.fon_vocab = {"<pad>": 0, "b": 1, "ɔ": 2, "t": 3}
        model.fon_blank = 0
        model.logits.return_value = np.eye(4)[[1, 2, 3]]
        with patch("servicio.ipa_esperada", return_value=("bɑːt", ["B", "AA", "T"])), \
                patch("servicio.referencias_contextuales", return_value=["bɑːt"]):
            result = comparar_palabras(model, np.zeros(1600), [{"text": "bought.", "start": 0, "end": .06}])
        model.logits.assert_called_once()
        self.assertEqual(result[0]["word"], "bought.")
        self.assertEqual(result[0]["heard"], "bɔt")
        self.assertEqual(result[0]["differences"], 0)
        self.assertEqual(result[0]["reference_source"], "cmudict-1.1.3")
        self.assertEqual("".join(s["text"] for s in result[0]["reference_segments"]), result[0]["expected"])
        self.assertFalse(any(s["differs"] for s in result[0]["reference_segments"]))


if __name__ == "__main__":
    unittest.main()
