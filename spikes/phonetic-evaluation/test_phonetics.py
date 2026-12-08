import itertools
import unittest

import numpy as np
from scipy.special import logsumexp

from metrics import counts, select_threshold, speaker_bootstrap
from phonetics import edit_alignment, forced_align, group_log_probs, parse_annotation


class PhoneticsTest(unittest.TestCase):
    def test_alignment_matches_exhaustive_ctc_paths(self):
        # Independiente del DP: enumerar todas las rutas posibles y colapsarlas.
        rng = np.random.default_rng(7)
        for target in [[1, 2], [1, 1], [2]]:
            logits = rng.normal(size=(5, 3))
            logp = logits - logsumexp(logits, axis=1, keepdims=True)
            paths = []
            for path in itertools.product(range(3), repeat=5):
                collapsed = [p for i, p in enumerate(path) if p and (not i or p != path[i - 1])]
                if collapsed == target:
                    paths.append(sum(logp[t, p] for t, p in enumerate(path)))
            states = forced_align(logp, target)
            labels = [0]
            for t in target:
                labels.extend([t, 0])
            actual = sum(logp[t, labels[s]] for t, s in enumerate(states))
            self.assertAlmostEqual(actual, max(paths))

    def test_repeated_label_needs_blank(self):
        with self.assertRaises(ValueError):
            forced_align(np.zeros((2, 2)), [1, 1])
        states = forced_align(np.zeros((3, 2)), [1, 1])
        self.assertEqual(list(states), [1, 2, 3])

    def test_probability_mass_preserved(self):
        vocab = {"<pad>": 0, "t": 1, "ɾ": 2, "alien": 3}
        grouped = group_log_probs(np.array([[1., 2., 3., 4.]]), vocab)
        np.testing.assert_allclose(np.exp(grouped).sum(axis=1), 1.)

    def test_huper_word_separator_is_not_an_observed_phone(self):
        from phonetics import greedy_decode, PHONES
        vocab = {"<PAD>": 0, "|": 1, "AA": 2, "T": 3}
        logits = np.array([[0., 0., 20., 0.], [0., 20., 0., 0.], [0., 0., 20., 0.]])
        grouped = group_log_probs(logits, vocab, "arpabet")
        self.assertEqual(greedy_decode(grouped), [PHONES.index("AA"), PHONES.index("AA")])

    def test_annotation_case_whitespace_stress_and_deviation(self):
        self.assertEqual(parse_annotation(" IH0, IY*, S "),
                         {"expected": "IH", "observed": "IY", "kind": "substitution"})
        self.assertEqual(parse_annotation("T, sil, d")["kind"], "deletion")
        self.assertEqual(parse_annotation("sil,AX,a")["expected"], "SIL")
        self.assertEqual(parse_annotation("AH0")["kind"], "correct")
        with self.assertRaises(ValueError):
            parse_annotation("AH,err,unknown")

    def test_edit_alignment_preserves_expected_denominator(self):
        matched, inserted, distance = edit_alignment([1, 2, 3], [1, 4, 2])
        self.assertEqual(matched, [1, 4, 2])
        self.assertEqual(distance, 2)
        matched, inserted, distance = edit_alignment([1, 2], [1, 4, 2])
        self.assertEqual(matched, [1, 2])
        self.assertEqual(inserted, [{"after_unit": 0, "observed": 4}])
        self.assertEqual(distance, 1)


def row(score, error, speaker="a", disagreement=True):
    return {"score": score, "kind": "substitution" if error else "correct", "speaker": speaker,
            "free_disagreement": disagreement, "observed": "S", "reference_observed": "S"}


class MetricsTest(unittest.TestCase):
    def test_no_detections_does_not_satisfy_goal(self):
        result = counts([row(.2, True)], 1.)
        self.assertIsNone(result["precision"])
        self.assertFalse(result["goal_met"])
        self.assertEqual(result["FA"], 1)

    def test_select_maximum_recall_subject_to_precision(self):
        rows = [row(5, True), row(4, True), row(3, False), row(2, True), row(1, False)]
        threshold, result, curve = select_threshold(rows)
        self.assertEqual(threshold, 2)
        self.assertEqual(result["precision"], .75)
        self.assertEqual(result["recall"], 1.)

    def test_tied_scores_are_never_split(self):
        threshold, result, curve = select_threshold([row(1, True), row(1, False)])
        self.assertEqual(len(curve), 1)
        self.assertEqual(result["precision"], .5)
        self.assertFalse(result["goal_met"])

    def test_gate_keeps_errors_in_denominator(self):
        result = counts([row(5, True, disagreement=False), row(4, False)], 1, gated=True)
        self.assertEqual(result["FA"], 1)
        self.assertEqual(result["FR"], 1)

    def test_bootstrap_seed_and_zero_denominators(self):
        rows = [row(1, True, "a"), row(0, False, "b")]
        result = speaker_bootstrap(rows, .5, repeats=100)
        self.assertEqual(result, speaker_bootstrap(rows, .5, repeats=100))
        self.assertGreater(result["intervals"]["precision"]["undefined_replicates"], 0)


if __name__ == "__main__":
    unittest.main()
