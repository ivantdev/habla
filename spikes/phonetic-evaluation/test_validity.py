import unittest

from validity import validate_anchor


class ValidityTest(unittest.TestCase):
    profile = {"min_rms": .001, "min_coverage": .5, "max_mean_posterior": 5.}
    usable = {"rms": .05, "matched_phone_coverage": .8, "mean_expected_posterior_nats": 2., "duration_seconds": 3.}

    def test_pronunciation_errors_are_not_a_rejection_reason(self):
        features = {**self.usable, "pronunciation_errors": 12}
        self.assertEqual(validate_anchor(features, self.profile)["status"], "valid")

    def test_silence_and_insufficient_text_support_have_separate_reasons(self):
        silence = {**self.usable, "rms": 0.}
        wrong_text = {**self.usable, "matched_phone_coverage": .1}
        self.assertEqual(validate_anchor(silence, self.profile)["reason"], "insufficient_signal_energy")
        self.assertEqual(validate_anchor(wrong_text, self.profile)["reason"], "insufficient_text_support")

    def test_nonfinite_features_never_pass(self):
        self.assertEqual(validate_anchor({**self.usable, "rms": float("nan")}, self.profile)["status"], "invalid")


if __name__ == "__main__":
    unittest.main()
