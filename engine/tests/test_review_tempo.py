import unittest
import numpy as np
from hgpt_engine.review_tempo import samples, interpolate, PHASES


class ReviewTempoTests(unittest.TestCase):
    def test_duration_and_direction(self):
        for name, (turn, end) in PHASES.items():
            times = samples(name)
            self.assertEqual(turn + end, 90)
            self.assertEqual(len(times), 90)
            self.assertEqual(times[0], 0)
            self.assertEqual(times[turn], 40)
            self.assertTrue(np.all(np.diff(times[:turn+1]) > 0))
            sign = 1 if name == '11' else -1
            self.assertTrue(np.all(sign*np.diff(times[turn:]) > 0))

    def test_bounds_and_constant_poses(self):
        for name in PHASES:
            def read(i):
                self.assertIn(i, range(80 if name == '11' else 41))
                return np.ones(3,dtype=np.float32)
            for t in samples(name):
                np.testing.assert_array_equal(interpolate(read,t,name=='11'), np.ones(3))

    def test_preserve_frames(self):
        for i in range(80):
            self.assertEqual(interpolate(lambda index:index,i,True),i)
