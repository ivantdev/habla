import unittest

import numpy as np

from recognition import compare_reference, ctc_symbols, normalized_atoms


class RecognitionTest(unittest.TestCase):
    def test_same_diphthong_representation_has_same_distance(self):
        fused = compare_reference(["P", "L", "EY"], ["p", "l", "eɪ"])
        atomic = compare_reference(["P", "L", "EY"], ["pʰ", "l", "e", "ɪ"])
        self.assertEqual(fused["distance"], 0)
        self.assertEqual(atomic["distance"], 0)
        self.assertEqual(fused["reference_units"], atomic["reference_units"])

    def test_unknown_symbols_are_preserved(self):
        self.assertNotEqual(normalized_atoms(["alien-a"]), normalized_atoms(["alien-b"]))
        result = compare_reference(["P"], ["alien-a", "p"])
        self.assertEqual(result["distance"], 1)
        self.assertEqual(result["observed_unmapped_symbols"], ["alien-a"])

    def test_narrow_allophones_do_not_penalize_english_phonemic_comparison(self):
        broad = compare_reference(["EH", "S", "K", "ER"], ["ɛ", "s", "k", "ɚ"])
        narrow = compare_reference(["EH", "S", "K", "ER"], ["ɛ̃", "sʰ", "kʰ", "ɝ"])
        self.assertEqual(broad["distance"], 0)
        self.assertEqual(narrow["distance"], 0)
        self.assertEqual(narrow["observed_unmapped_symbols"], [])

    def test_ctc_collapse_precedes_inventory_projection(self):
        vocab = {"<pad>": 0, "t": 1, "ɾ": 2}
        ids = [1, 1, 0, 1, 2]
        logits = np.eye(3)[ids]
        self.assertEqual(ctc_symbols(logits, vocab), ["t", "t", "ɾ"])
        self.assertEqual(normalized_atoms(ctc_symbols(logits, vocab)), ["T", "T", "T"])

    def test_edit_counts_conserve_distance(self):
        result = compare_reference(["P", "L", "IY", "Z"], ["b", "iː", "z", "k"])
        self.assertEqual(result["distance"], result["substitutions"] + result["deletions"] + result["insertions"])


if __name__ == "__main__":
    unittest.main()
