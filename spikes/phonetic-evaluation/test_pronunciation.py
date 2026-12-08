import unittest

from pronunciation import atoms, compare, lexical_variants, symbols


def reference(ipa, source="fixture"):
    return {"ipa": ipa, "source": source}


class PronunciationTest(unittest.TestCase):
    def test_alternative_reference_preserves_native_recognition(self):
        original = ["b", "ɔ", "t"]
        references = [reference("bɑːt"), reference("bɔːt", "cmudict-1.1.3")]
        result = compare(original, references)
        self.assertEqual(result["heard"], "bɔt")
        self.assertEqual(result["expected"], "bɔːt")
        self.assertEqual(result["comparison_status"], "variant")
        self.assertEqual(result["differences"], 0)
        self.assertEqual("".join(s["text"] for s in result["segments"]), result["heard"])
        self.assertEqual(original, ["b", "ɔ", "t"])

    def test_substitution_marks_only_the_recognized_sound(self):
        result = compare(["b", "æ", "t"], [reference("pæt")])
        self.assertEqual(result["differences"], 1)
        self.assertEqual([s["text"] for s in result["segments"] if s["differs"]], ["b"])
        self.assertEqual(result["comparison_status"], "difference")

    def test_insertion_marks_only_the_extra_recognized_sound(self):
        result = compare(["p", "l", "iː", "z", "k"], [reference("pliːz")])
        self.assertEqual(result["differences"], 1)
        self.assertEqual([s["text"] for s in result["segments"] if s["differs"]], ["k"])

    def test_missing_sound_is_separate_and_not_invented_in_heard_ipa(self):
        result = compare(["p", "l", "iː"], [reference("pliːz")])
        self.assertEqual(result["heard"], "pliː")
        self.assertEqual(result["segments"][-1], {"text": "", "differs": True, "missing_reference": "z"})
        self.assertEqual("".join(s["text"] for s in result["segments"]), result["heard"])

    def test_unknown_and_empty_recognition_abstain(self):
        for observed in [[], ["☃"], ["t", "☃"]]:
            result = compare(observed, [reference("t")])
            self.assertIsNone(result["differences"])
            self.assertIsNone(result["segments"])
            self.assertEqual(result["comparison_status"], "unavailable")

    def test_unsupported_reference_does_not_accept_a_partial_mapping(self):
        result = compare(["t"], [reference("tʔ")])
        self.assertEqual(result["comparison_status"], "unavailable")

    def test_diphthongs_affricates_and_allophones_are_symmetric(self):
        for observed in [["tʃ", "eɪ"], ["t", "ʃ", "e", "ɪ"], ["t͡ʃ", "eɪ"]]:
            self.assertEqual(compare(observed, [reference("tʃeɪ")])["differences"], 0)
        self.assertEqual(compare(["pʰ", "ɛ̃", "ɝ"], [reference("pɛɚ")])["differences"], 0)
        self.assertEqual(atoms(symbols("t͡ʃ"))[0], ["T", "SH"])

    def test_lexical_variants_are_scoped_to_the_word(self):
        self.assertEqual(set(lexical_variants("bought")), {"bɑːt", "bɔːt"})
        self.assertEqual(set(lexical_variants("read")), {"ɹɛd", "ɹiːd"})
        self.assertEqual(set(lexical_variants("a")), {"ə", "eɪ"})
        self.assertEqual(set(lexical_variants("can")), {"kæn", "kən"})
        self.assertEqual(lexical_variants("unknown"), [])
        # No equivalencia vocálica global para ocultar contrastes de otras palabras.
        self.assertGreater(compare(["p", "ɑ", "t"], [reference("pɔt")])["differences"], 0)

    def test_repeated_sounds_are_not_collapsed_by_comparison(self):
        self.assertEqual(compare(["t", "t"], [reference("t")])["differences"], 1)


if __name__ == "__main__":
    unittest.main()
