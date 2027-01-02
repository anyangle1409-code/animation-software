import unittest
import numpy as np
from hgpt_engine.secondary_motion import frame, influence


class SecondaryMotion(unittest.TestCase):
    def setUp(self):
        self.weights = influence([[11],[40],[4],[4],[64]],np.ones((5,1)))
        self.p = np.array([[-.28,.82,.1],[.28,.82,.1],[0,1.,.13],[0,1.,-.15],[0,1.35,.1]])
        self.n = np.tile([0.,0.,1.],(5,1))

    def pose(self,number,i,emphasis=1.):
        data=[(self.p.copy(),self.n.copy()) for j in range(9)]
        frame(number,i,data,[self.weights]*2,emphasis=emphasis)
        return data

    def test_motion_and_anchors(self):
        low,high=[self.pose('09',i) for i in (0,35)]
        self.assertGreater(np.linalg.norm(low[0][0][2]-high[0][0][2]),.005)
        for data in (low,high):
            np.testing.assert_allclose(data[0][0][3],self.p[3])
            for mesh in (2,3,4):
                np.testing.assert_array_equal(data[mesh][0],self.p)

    def test_grip_and_loop(self):
        for name in ('06','09','11'):
            np.testing.assert_allclose(self.pose(name,0),self.pose(name,180),atol=1e-7)
            for i in range(0,180,15):
                data=self.pose(name,i)
                for side in (0,1):
                    np.testing.assert_allclose(data[0][0][side],data[5+2*side][0][side],atol=1e-7)

    def test_extra_motion_stays_local(self):
        for name in ('06','09','11'):
            self.assertTrue(np.allclose(self.pose(name,0,1.35),self.pose(name,180,1.35)))
            for i in range(0,180,15):
                old=self.pose(name,i)
                new=self.pose(name,i,1.35)
                for mesh in (2,3,4):
                    np.testing.assert_array_equal(old[mesh],new[mesh])
                for side in (0,1):
                    np.testing.assert_allclose(new[0][0][side],new[5+2*side][0][side],atol=1e-7)
                if name!='06':
                    np.testing.assert_allclose(old[0][0][3:],new[0][0][3:],atol=1e-7)
        self.assertGreater(self.pose('09',0,1.35)[0][0][2,2],self.pose('09',0)[0][0][2,2])
