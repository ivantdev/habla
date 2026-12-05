import unittest

import numpy as np

from xeus import atomic_log_probs, score_xeus


class XeusTest(unittest.TestCase):
    def test_diphthong_keeps_one_expected_phone_with_two_acoustic_atoms(self):
        vocab = {"<blank>": 0, "<sos>": 1, "<eos>": 2, "<unk>": 3, "a": 4, "ɪ": 5}
        logits = np.full((5, 6), -15.)
        logits[:, 0] = 1.
        logits[1, 4] = 15.
        logits[3, 5] = 15.
        units, insertions, distance, atoms = score_xeus(logits, vocab, ["AY"], .1)
        self.assertEqual(len(units), 1)
        self.assertEqual(atoms, 2)
        self.assertEqual(distance, 0)
        self.assertFalse(units[0]["free_disagreement"])
        self.assertFalse(units[0]["diagnostic_available"])
        self.assertLess(units[0]["posterior_score"], .001)

    def test_grouping_preserves_probability_and_allophones(self):
        vocab = {"<blank>": 0, "<sos>": 1, "<eos>": 2, "<unk>": 3, "kʰ": 4, "ə˞": 5}
        logits = np.zeros((2, 6))
        logp = atomic_log_probs(logits, vocab)
        np.testing.assert_allclose(np.exp(logp).sum(axis=1), 1.)


if __name__ == "__main__":
    unittest.main()
