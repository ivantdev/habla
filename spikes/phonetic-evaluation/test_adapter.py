import unittest

from adapter import to_phonetic_result


class AdapterTest(unittest.TestCase):
    def fixture(self, units, approved=()):
        return to_phonetic_result(units=units,
            profile={"method": "posterior_score", "thresholds": {"TH": 2., "T": 3., "IH": None}},
            practice_id="fixture-practice", source_audio_id="fixture-audio", anchor_phrase_id="a1",
            anchor_set_version="fixture-v1", evaluator_version="fixture-e1", calibration_version="fixture-c1",
            approved_units=set(approved))

    def test_coverage_preserves_denominators_and_uncertainty(self):
        units = [{"unit": i, "expected": p, "posterior_score": s, "start_ms": i * 100, "end_ms": i * 100 + 80}
                 for i, (p, s) in enumerate([("TH", 4.), ("T", .1), ("IH", 5.)])]
        result = self.fixture(units, ["a1:phone:0"])
        self.assertEqual([r["status"] for r in result["coverage"]], ["evaluated", "evaluated", "not_evaluated"])
        self.assertEqual(len(result["evidence"]), 1)
        self.assertEqual(result["evidence"][0]["decision_threshold"], 2.)
        self.assertNotIn("observed_sound", result["evidence"][0])

    def test_changing_acoustic_score_changes_evidence_with_same_reference(self):
        unit = {"unit": 0, "expected": "TH", "posterior_score": 4., "start_ms": 20, "end_ms": 80}
        a = self.fixture([unit], ["a1:phone:0"])
        b = self.fixture([{**unit, "posterior_score": .1}], ["a1:phone:0"])
        self.assertEqual(len(a["evidence"]), 1)
        self.assertEqual(b["evidence"], [])
        self.assertEqual(len(b["coverage"]), 1)

    def test_no_pedagogical_review_means_no_publishable_error(self):
        unit = {"unit": 0, "expected": "TH", "posterior_score": 4., "start_ms": 20, "end_ms": 80}
        self.assertEqual(self.fixture([unit])["evidence"], [])

    def test_replay_has_stable_ids_and_duplicates_fail(self):
        unit = {"unit": 0, "expected": "TH", "posterior_score": 4., "start_ms": 20, "end_ms": 80}
        self.assertEqual(self.fixture([unit]), self.fixture([unit]))
        with self.assertRaises(ValueError):
            self.fixture([unit, unit])


if __name__ == "__main__":
    unittest.main()
