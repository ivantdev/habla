import itertools
import unittest

import numpy as np
from scipy.special import logsumexp

from ctc_gop import alignment_free_gop


class CtcGopTest(unittest.TestCase):
    def test_ratio_against_exhaustive_path_enumeration(self):
        logits = np.array([[1., 3., 0.], [2., 0., 1.], [0., 1., 3.], [2., 0., 1.]])
        logp = logits - logsumexp(logits, axis=1, keepdims=True)
        probabilities = {}
        for path in itertools.product(range(3), repeat=4):
            seq = tuple(p for i, p in enumerate(path) if p and (not i or p != path[i - 1]))
            probabilities[seq] = probabilities.get(seq, 0.) + np.exp(sum(logp[t, p] for t, p in enumerate(path)))
        scores, observed = alignment_free_gop(logp, [1, 2])
        for i, sequences in enumerate([[(1, 2), (2, 2), (2,)], [(1, 1), (1, 2), (1,)]]):
            expected = np.log(sum(probabilities.get(seq, 0.) for seq in sequences) / probabilities[(1, 2)])
            self.assertAlmostEqual(scores[i], expected, places=5)

    def test_single_phone_deletion_and_repeated_neighbors(self):
        logp = np.log(np.array([[.8, .1, .1], [.8, .1, .1], [.8, .1, .1]]))
        scores, hypotheses = alignment_free_gop(logp, [1])
        self.assertEqual(hypotheses, [0])
        self.assertGreater(scores[0], 1.)
        scores, hypotheses = alignment_free_gop(logp, [1, 1])
        self.assertTrue(all(np.isfinite(scores)))


if __name__ == "__main__":
    unittest.main()
