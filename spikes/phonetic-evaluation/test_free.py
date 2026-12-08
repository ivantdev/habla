import unittest

import numpy as np
from scipy.special import logsumexp

from phonetics import PHONES
from rescore_free import free_scores


class FreeScoreTest(unittest.TestCase):
    def test_observed_segment_retains_evidence_against_expected_phone(self):
        logits = np.full((3, len(PHONES)), -15.)
        logits[:, 0] = 1.
        logits[1, PHONES.index("T")] = 10.
        logp = logits - logsumexp(logits, axis=1, keepdims=True)
        unit = {"expected": "TH", "posterior_score": .3, "start_ms": 0, "end_ms": 20}
        result = free_scores(logp, [unit], {}, .06)[0]
        self.assertEqual(result["observed"], "T")
        self.assertGreater(result["score"], 20.)
        self.assertEqual((result["start_ms"], result["end_ms"]), (20, 40))

    def test_no_recognized_phone_uses_finite_acoustic_fallback(self):
        logp = np.full((3, len(PHONES)), -15.)
        logp[:, 0] = 0.
        unit = {"expected": "TH", "posterior_score": .3, "start_ms": 0, "end_ms": 20}
        result = free_scores(logp, [unit], {}, .06)[0]
        self.assertEqual(result["score"], .3)
        self.assertEqual(result["observed"], "SIL")


if __name__ == "__main__":
    unittest.main()
