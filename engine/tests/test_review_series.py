import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.review_series import EXERCISES, PRESSES, schedule, evaluate
from hgpt_engine.secondary_motion import influence


class ReviewSeries(unittest.TestCase):
    def setUp(self):
        base=np.array([[-.29,1.08,.12],[.29,1.08,.12],[0,1.32,.12],[0,.42,.1]],dtype='f')
        self.neutral=np.stack([base,np.tile([0.,0.,1.],(4,1))]).astype('f')
        self.original=np.stack([self.neutral]*9)
        m=influence([[11],[40],[4],[74]],np.ones((4,1)))
        self.masks=[m,m]

    def test_trajectory_and_seam(self):
        for number in EXERCISES:
            self.assertEqual(len(schedule(number)),90)
            def read(i):
                self.assertIn(i,range(80 if number in PRESSES else 41))
                return self.original
            def get(i):
                return evaluate(number,i,read,lambda a:a,self.masks)
            np.testing.assert_allclose(get(0),get(180),atol=1e-6)
            for i in [0,36,51,90,126,141,179]:
                result=get(i)
                np.testing.assert_allclose(result[2:5],self.original[2:5],atol=1e-7)
                np.testing.assert_allclose(result[0,0,3],self.neutral[0,3],atol=1e-7)
                for k in (0,1):
                    np.testing.assert_allclose(result[0,0,k],result[5+k*2,0,k],atol=1e-6)
                self.assertTrue(np.isfinite(result).all())
        np.testing.assert_array_equal(self.original,np.stack([self.neutral]*9))

    def test_alternating_arms(self):
        def read(i):
            data=self.original.copy()
            data[0,0,:2,1]+=i*.005
            data[5:9,0,:,1]+=i*.005
            return data
        for number in ['06','07']:
            for index,side in [(36,1),(126,0)]:
                data=evaluate(number,index,read,lambda a:a,self.masks)
                self.assertGreater(data[0,0,side,1]-data[0,0,1-side,1],.15)
                np.testing.assert_allclose(data[0,0,side],data[5+side*2,0,side],atol=1e-6)

    def test_invalid_clip(self):
        with self.assertRaises(ValueError):
            schedule('00')
