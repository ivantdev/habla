import io
import unittest
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf

from web_demo import DEMO_MODELS, Engine, checked_text, decode_audio, reference


class WebDemoTest(unittest.TestCase):
    def wav(self, samples, rate):
        stream = io.BytesIO()
        sf.write(stream, samples, rate, format="WAV", subtype="PCM_16")
        return stream.getvalue()

    def test_decode_remixes_and_resamples_real_audio(self):
        rate = 48000
        mono = .1 * np.sin(2 * np.pi * 440 * np.arange(rate) / rate)
        audio = decode_audio(self.wav(np.stack([mono, mono], axis=1), rate))
        self.assertEqual(audio.shape, (16000,))
        hz = np.fft.rfftfreq(len(audio), 1 / 16000)[np.abs(np.fft.rfft(audio)).argmax()]
        self.assertAlmostEqual(hz, 440, delta=1)

    def test_invalid_or_excessive_audio_is_rejected(self):
        for data in [b"", b"not an audio", self.wav(np.zeros(16000 * 21), 16000),
                     self.wav(np.zeros(1600), 16000)]:
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                decode_audio(data)

    def test_text_validation_preserves_english_sentence(self):
        self.assertEqual(checked_text("  Please leave the blue plate. "), "Please leave the blue plate.")
        for value in [None, [], "", "1234", "a" * 181, "Hello\nworld"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                checked_text(value)

    def test_reference_display_preserves_reductions_and_compounds(self):
        generated = {"ipa": "ð|ə f|ɔːɹ", "phones": ["DH", "AH", "F", "AO", "R"], "unsupported_tokens": []}
        with patch("web_demo.reference_from_text", return_value=generated):
            self.assertEqual(reference("the floor")["unit_ipa"], ["ð", "ə", "f", "ɔː", "ɹ"])

    def test_expected_text_does_not_change_free_transcription(self):
        engine = Engine.__new__(Engine)
        engine.key = "w2v2-base"
        engine.config = DEMO_MODELS[engine.key]
        engine.profile = {"thresholds": {}, "calibration_version": "fixture"}
        engine.blank_id = 0
        engine.vocab = {"<pad>": 0, "p": 1, "b": 2}
        engine.infer = Mock(return_value=np.array([[0., 10., -10.], [10., 0., 0.]]))
        results = []
        for phone, ipa in [("P", "p"), ("B", "b")]:
            with patch("web_demo.reference", return_value={"phones": [phone], "unit_ipa": [ipa]}):
                results.append(engine.analyze(np.full(16000, .1, dtype=np.float32), "fixture"))
        self.assertEqual(results[0]["observed_ipa"], results[1]["observed_ipa"])
        self.assertEqual(results[0]["reference_comparison"]["distance"], 0)
        self.assertEqual(results[1]["reference_comparison"]["distance"], 1)


if __name__ == "__main__":
    unittest.main()
