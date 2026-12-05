import shutil
import unittest

from audit_g2p import parse_ipa, reference_from_text


class G2PTest(unittest.TestCase):
    def test_compounds_preserve_diphthongs_and_phoneme_order(self):
        phones, unknown = parse_ipa("ˈaɪ|əl ɔːɹ iə")
        self.assertEqual(phones, ["AY", "AH", "L", "AO", "R", "IY", "AH"])
        self.assertEqual(unknown, [])

    def test_unknown_sound_invalidates_whole_reference(self):
        phones, unknown = parse_ipa("s|ˈɜː|ʔ|n̩")
        self.assertIsNone(phones)
        self.assertEqual(unknown, ["ʔ"])

    @unittest.skipUnless(shutil.which("espeak-ng"), "Requiere eSpeak NG")
    def test_final_word_is_complete_via_stdin(self):
        self.assertEqual(reference_from_text("time")["phones"], ["T", "AY", "M"])
        self.assertEqual(reference_from_text("This is a game")["phones"][-3:], ["G", "EY", "M"])


if __name__ == "__main__":
    unittest.main()
