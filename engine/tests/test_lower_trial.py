import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.lower_trial import solve


class LegTrial(unittest.TestCase):
    def test_tracking_and_lengths(self):
        for sign in (-1,1):
            h=np.array([sign*.08,.91,.016])
            k=np.array([sign*.13,.51,-.026])
            a=np.array([sign*.166,.091,-.063])
            for t in np.linspace(0,1,41):
                delta=np.array([0,-.439*t**1.68,-.247*t])
                moved=solve(h,k,a,delta,.065*t**1.5)
                self.assertAlmostEqual(moved[0],k[0]+sign*.065*t**1.5)
                self.assertAlmostEqual(np.linalg.norm(moved-a),np.linalg.norm(k-a))
                self.assertAlmostEqual(np.linalg.norm(moved-h-delta),np.linalg.norm(k-h))

    def test_out_of_reach(self):
        with self.assertRaises(ValueError):
            solve(np.array([.1,.9,0]),np.array([.1,.5,0]),np.array([.1,.1,0]),np.array([0,1,0]),0)
