import unittest

from phonoryx import word_reference
from evaluate_phonoryx import decisions, predict
from metrics import counts


class PhonoryxTest(unittest.TestCase):
    def test_word_mapping_uses_only_text_and_preserves_canonical_units(self):
        lexicon = {"a": [["AH0"]], "cat": [["K", "AE1", "T"]]}
        words, phones, mapping, distance = word_reference("A cat.", lexicon)
        self.assertEqual((words, phones, mapping, distance), (["A", "cat"], ["AH", "K", "AE", "T"], [0, 1, 1, 1], 0))
        _, phones, mapping, _ = word_reference("A cat.", lexicon, ["AH", "K", "AE", "S", "T"])
        self.assertEqual(phones, ["AH", "K", "AE", "S", "T"])
        self.assertEqual(mapping, [0, 1, 1, 1, 1])
        _, _, mapping, _ = word_reference("A cat.", lexicon, ["AH", "S", "K", "AE", "T"])
        self.assertIsNone(mapping[1])  # No inventar a qué palabra pertenece la frontera.
        with self.assertRaises(ValueError):
            word_reference("Unknown", lexicon)

    def test_unavailable_quality_cannot_generate_detection_or_hide_missed_error(self):
        rows = [{"score": 1., "expected": "P", "kind": "substitution", "quality_available": True, "diagnostic_available": False},
                {"score": -1., "expected": "P", "kind": "substitution", "quality_available": False, "diagnostic_available": False},
                {"score": .1, "expected": "P", "kind": "correct", "quality_available": True, "diagnostic_available": False}]
        threshold = predict(rows, "global_p70", {"target_precision": .70})
        output = decisions(rows, threshold)
        self.assertEqual(counts(output, 0.)["recall"], .5)
        self.assertFalse(output[1]["evaluated"])
        self.assertEqual(predict([rows[1]], "global_p70", {"target_precision": .70}), {})


if __name__ == "__main__":
    unittest.main()
