import unittest
import numpy as np

from analyze import likely_singing


class AudioModeTest(unittest.TestCase):
    def test_sustained_accompaniment_with_interspersed_vocals(self):
        self.assertTrue(likely_singing(np.full(16000 * 20, 0.1), 0.45))

    def test_music_volume_changes_between_sections(self):
        audio = np.repeat([0.02, 0.25, 0.04], 16000 * 30)
        self.assertTrue(likely_singing(audio, 0.4))

    def test_dialogue_with_quiet_background_and_silence(self):
        audio = np.tile(np.repeat([0.003, 0.2, 0.003, 0.2], 1600), 50)
        self.assertFalse(likely_singing(audio, 0.5))
        self.assertFalse(likely_singing(np.zeros_like(audio), 0))

    def test_continuous_dialogue_or_instrumental_only(self):
        audio = np.full(16000 * 20, 0.1)
        self.assertFalse(likely_singing(audio, 0.95))
        self.assertFalse(likely_singing(audio, 0.02))


if __name__ == "__main__":
    unittest.main()
