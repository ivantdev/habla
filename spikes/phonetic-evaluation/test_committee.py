import copy
import math
import unittest

from committee import classify, fuse, hypothesis
from evaluate_committee import predict, summary


class CommitteeTest(unittest.TestCase):
    def setUp(self):
        self.a = {"unit": 0, "expected": "B", "observed": "P", "posterior_score": 4.,
                  "free_disagreement": True, "start_ms": 100, "end_ms": 140}
        self.b = {**self.a, "posterior_score": 8., "start_ms": 160, "end_ms": 180}
        self.thresholds = {"w2v2-base": {"B": 3.}, "xeus": {"B": 6.}}

    def test_requires_same_alternative_and_evidence_in_both_models(self):
        self.assertTrue(classify(self.a, self.b, self.thresholds, "both_calibrated")["candidate"])
        for b in [{**self.b, "observed": "F"}, {**self.b, "free_disagreement": False},
                  {**self.b, "observed": "<other>"}]:
            result = classify(self.a, b, self.thresholds, "base_corroborated")
            self.assertFalse(result["candidate"])
            self.assertEqual(result["status"], "not_evaluated")

    def test_each_model_keeps_own_threshold_and_boundary(self):
        a = {**self.a, "posterior_score": 3.}
        b = {**self.b, "posterior_score": 5.}
        self.assertTrue(classify(a, b, self.thresholds, "base_corroborated")["candidate"])
        self.assertFalse(classify(a, b, self.thresholds, "both_calibrated")["candidate"])
        self.assertFalse(classify({**a, "posterior_score": 2.9}, b, self.thresholds, "base_corroborated")["candidate"])

    def test_joint_threshold_is_used_only_with_same_corroborating_gate(self):
        thresholds = {**self.thresholds, "agreement_calibrated": {"B": 2.}, "base_p80": {"B": 5.}}
        a = {**self.a, "posterior_score": 2.5}
        self.assertTrue(classify(a, self.b, thresholds, "agreement_calibrated")["candidate"])
        self.assertFalse(classify(a, {**self.b, "observed": "F"}, thresholds, "agreement_calibrated")["candidate"])
        self.assertFalse(classify(self.a, self.b, thresholds, "base_p80")["candidate"])

    def test_missing_calibration_and_bad_evidence_abstain(self):
        thresholds = {"w2v2-base": {}, "xeus": {"B": 6.}}
        self.assertEqual(classify(self.a, self.b, thresholds, "base_corroborated")["reason"], "sound_not_calibrated")
        for b in [{**self.b, "posterior_score": math.nan}, {**self.b, "end_ms": 0}]:
            self.assertEqual(classify(self.a, b, self.thresholds, "base_corroborated")["status"], "not_evaluated")
        self.assertTrue(classify(self.a, {**self.b, "posterior_score": math.nan}, self.thresholds, "base")["candidate"])

    def test_interval_boundary_and_representation(self):
        for gap, expected in [(80, True), (81, False)]:
            b = {**self.b, "start_ms": 140 + gap, "end_ms": 160 + gap}
            self.assertEqual(classify(self.a, b, self.thresholds, "base_corroborated")["candidate"], expected)
        self.assertEqual(hypothesis("EY CH"), hypothesis("E IH T SH"))
        self.assertNotEqual(hypothesis("P"), hypothesis("B"))
        with self.assertRaises(ValueError):
            classify(self.a, {**self.b, "unit": 1}, self.thresholds, "base_corroborated")

    def test_labels_and_human_times_do_not_enter_predictions(self):
        a = {**self.a, "uid": "fixture/a", "speaker": "fixture", "l1": "Spanish", "kind": "correct"}
        b = {**self.b, **{k: a[k] for k in ("uid", "speaker", "l1", "kind")}}
        changed = {**a, "kind": "substitution", "human_start_ms": 99999, "reference_observed": "Z"}
        protocol = {"interval_max_gap_ms": 80}
        x = predict([(a, b)], self.thresholds, "base_corroborated", protocol)[0]
        y = predict([(changed, b)], self.thresholds, "base_corroborated", protocol)[0]
        self.assertEqual((x["status"], x["candidate"]), (y["status"], y["candidate"]))

    def test_abstention_does_not_raise_recall_by_removing_errors(self):
        rows = [{"kind": "substitution", "score": 1., "status": "evaluated", "candidate": True, "reason": "ok", "diagnostic_available": False},
                {"kind": "substitution", "score": -1., "status": "not_evaluated", "candidate": False, "reason": "disagreement"}]
        result = summary(rows)
        self.assertEqual(result["detection"]["recall"], .5)
        self.assertEqual(result["coverage"], .5)
        self.assertEqual(result["errors_not_evaluated"], 1)
        self.assertEqual(result["evaluated_no_candidate"], 0)

    def test_fusion_checks_same_audio_revisions_and_keeps_all_units(self):
        a = {"model_key": "w2v2-base", "revision": "base-fixed", "audio_sha256_pcm16k": "same-pcm",
             "reference": {"phones": ["B"]}, "units": [self.a]}
        b = {"model_key": "xeus", "revision": "xeus-fixed", "audio_sha256_pcm16k": "same-pcm",
             "reference": {"phones": ["B"]}, "units": [self.b]}
        profile = {"policy": "base_corroborated", "thresholds": self.thresholds, "interval_max_gap_ms": 80,
                   "calibration_version": "fixture", "method": "posterior_score", "protocol_sha256": "fixture-protocol",
                   "models": {"w2v2-base": {"revision": "base-fixed"}, "xeus": {"revision": "xeus-fixed"}}}
        result = fuse(a, b, profile)
        self.assertEqual(result["opportunities"], 1)
        self.assertEqual(result["candidate_count"], 1)
        self.assertNotIn("observed_sound", result["units"][0])
        self.assertNotIn("confidence", result["units"][0])
        self.assertFalse(result["units"][0]["diagnostic_available"])
        self.assertEqual(result["units"][0]["model_evidence"]["xeus"]["threshold"], 6.)
        for changes in [{"audio_sha256_pcm16k": "other-audio"}, {"revision": "other-revision"},
                        {"reference": {"phones": ["P"]}}, {"units": []}]:
            with self.assertRaises(ValueError):
                fuse(a, {**b, **changes}, profile)
        original = copy.deepcopy(a)
        fuse(a, b, profile)
        self.assertEqual(a, original)
        with self.assertRaises(ValueError):
            fuse({**a, "reference": {"phones": ["B", "B"]}}, {**b, "reference": {"phones": ["B", "B"]}}, profile)


if __name__ == "__main__":
    unittest.main()
