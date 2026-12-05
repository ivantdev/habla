import unittest

from calibrate import apply, fit
from metrics import counts


class CalibrateTest(unittest.TestCase):
    def rows(self, speakers):
        return [{"expected": "TH", "score": 2., "kind": "substitution" if i < 20 else "correct",
                 "speaker": speakers[i % len(speakers)], "free_disagreement": True,
                 "reference_observed": "T", "observed": "T"} for i in range(25)]

    def test_fixed_threshold_requires_evidence_from_multiple_speakers(self):
        one_speaker, _ = fit(self.rows(["a"]), target_precision=.8)
        self.assertIsNone(one_speaker["TH"])
        thresholds, _ = fit(self.rows(["a", "b", "c"]), target_precision=.8)
        self.assertEqual(thresholds["TH"], 2.)

    def test_suppression_retains_missed_errors_in_recall_denominator(self):
        rows = self.rows(["a"])
        thresholds, _ = fit(rows)
        result = counts(apply(rows, thresholds), 0.)
        self.assertEqual(result["FA"], 20)
        self.assertIsNone(result["precision"])
        self.assertFalse(result["goal_met"])


if __name__ == "__main__":
    unittest.main()
