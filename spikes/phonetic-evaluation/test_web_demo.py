import io
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

from web_demo import checked_text, decode_audio, reference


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


if __name__ == "__main__":
    unittest.main()
