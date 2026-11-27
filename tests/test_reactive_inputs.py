from array import array
import math
import unittest

from reactive_inputs import AudioMeter


class AudioMeterTests(unittest.TestCase):
    def test_bass_reacts_to_low_frequencies_and_decays_after_silence(self):
        rate = 48000
        meter = AudioMeter(rate, 2)
        tone = array('h', (int(3500 * math.sin(math.tau * 60 * (i // 2) / rate))
                           for i in range(4800))).tobytes()
        bass, mid, treble = meter.measure(tone)
        self.assertGreater(bass, mid)
        self.assertGreater(mid, treble)
        for _ in range(24):
            latest = meter.measure(bytes(len(tone)))
        self.assertLess(max(latest), 0.01)


if __name__ == '__main__':
    unittest.main()
