import unittest

from calibrate_contrasts import contrast_key, decision


class ContrastsTest(unittest.TestCase):
    def test_contrast_identity_and_unsupported_evidence(self):
        row = {"expected": "TH", "observed": "T", "free_disagreement": True, "posterior_score": 3.}
        profile = {"thresholds": {"TH:T": 3., "TH:S": 5.}}
        self.assertEqual(decision(row, profile)["status"], "review")
        self.assertEqual(decision({**row, "observed": "S"}, profile)["status"], "no_flag")
        for change in [{"observed": "<other>"}, {"free_disagreement": False}, {"posterior_score": float('nan')}]:
            self.assertIsNone(contrast_key({**row, **change}))
            self.assertEqual(decision({**row, **change}, profile)["status"], "uncalibrated")
        self.assertEqual(contrast_key(row), contrast_key({**row, "kind": "correct", "reference_observed": "TH", "human_start_ms": 999}))


if __name__ == "__main__":
    unittest.main()
