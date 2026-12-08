import itertools
import unittest

import numpy as np

from audit_options import audio_variants, representation_comparison
from decoding import prefix_beam


class OptionsTest(unittest.TestCase):
    def test_beam_sums_paths_including_repeated_tokens(self):
        probs = np.array([[.4, .5, .1], [.4, .4, .2], [.5, .1, .4]])
        exact = {}
        for path in itertools.product(range(3), repeat=3):
            collapsed = tuple(p for i, p in enumerate(path) if p and (i == 0 or p != path[i - 1]))
            exact[collapsed] = exact.get(collapsed, 0.) + np.prod([probs[t, p] for t, p in enumerate(path)])
        beam = prefix_beam(np.log(probs), width=100, frame_topk=3)
        for ids, logp in beam:
            self.assertAlmostEqual(np.exp(logp), exact.get(ids, 0.))
        self.assertEqual(beam[0][0], max(exact, key=exact.get))

    def test_affricate_tokenization_is_not_a_pronunciation_difference(self):
        for symbols in [["tʃ", "dʒ"], ["t͡ʃ", "d͡ʒ"], ["t", "ʃ", "d", "ʒ"]]:
            result = representation_comparison(["CH", "JH"], symbols)
            self.assertEqual(result["distance"], 0)
            self.assertEqual(result["reference_units"], 4)

    def test_candidate_preserves_target_english_contrasts(self):
        for expected, produced in [("B", "p"), ("IY", "ɪ"), ("S", "z"), ("V", "f"), ("TH", "t")]:
            self.assertEqual(representation_comparison([expected], [produced])["distance"], 1)

    def test_gain_does_not_clip_and_trim_keeps_quiet_margin(self):
        audio = np.r_[np.zeros(16000), np.full(16000, .1), np.zeros(16000)].astype(np.float32)
        variants, quality = audio_variants(audio)
        self.assertTrue(np.array_equal(audio, variants["original"]))
        self.assertLessEqual(np.max(np.abs(variants["gain_only"])), .95)
        self.assertEqual(quality["trim_start_seconds"], .8)
        self.assertEqual(quality["trim_end_seconds"], 2.2)
        self.assertEqual(representation_comparison(["B"], ["alien"])["distance"], 1)


if __name__ == "__main__":
    unittest.main()
