"""Synthetic geometry only. No private model is required."""
from pathlib import Path
import sys
import unittest
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'tools'))
from press_variant import arm
from hgpt_engine.press_transfer import arm_mask, transfer


class PressTrial(unittest.TestCase):
    def setUp(self):
        self.names = dict(upper=0,fore=1,hand=2,load=3,helper=4,twists=[(5,.5)])
        self.recipe = dict(elbow_yaw_deg=[22.,9.],handle_from_forward_deg=0.,helper_share=.5)
        self.pose = np.tile(np.eye(4),(6,3,1,1))
        self.pose[0,:,:3,3]=[-.21,1.4,0]
        self.pose[4]=self.pose[0]
        self.pose[1,:,:3,3]=[[-.45,1.4,.18],[-.28,1.69,.03],[-.45,1.4,.18]]
        self.pose[2,:,:3,3]=self.pose[1,:,:3,3]+[0,.29,0]
        self.pose[3,:,:3,3]=self.pose[2,:,:3,3]+[.01,.08,.01]
        self.pose[3,:,:3,:3]=[[0,0,1],[0,1,0],[-1,0,0]]
        self.pose[5,:,:3,3]=self.pose[1,:,:3,3]+[0,.15,0]

    def test_grip_and_repeat(self):
        for target in (0.,35.):
            moved=arm(self.pose,self.names,dict(self.recipe,handle_from_forward_deg=target))
            np.testing.assert_allclose(np.linalg.inv(moved[2])@moved[3],
                                       np.linalg.inv(self.pose[2])@self.pose[3],atol=1e-9)
            np.testing.assert_allclose(moved[3][:,2,2],-np.cos(np.deg2rad(target)),atol=1e-9)
            for k,v in moved.items():
                np.testing.assert_allclose(v[0],v[2])
            for a,b in [(0,1),(1,2)]:
                def lengths(chain):
                    return np.linalg.norm(chain[a][:,:3,3]-chain[b][:,:3,3],axis=1)
                np.testing.assert_allclose(lengths(moved),lengths(self.pose))

    def test_surface(self):
        changed=arm(self.pose,self.names,self.recipe)
        before=self.pose[:,0]
        after=np.stack([changed[k][0] for k in range(6)])
        p=np.array([[0,1.35,.08],before[3,:3,3],before[2,:3,3]])
        mask=arm_mask(p,*before[:3,:3,3])
        out=transfer(p,[mask],before,after,[(0,1,2)])
        np.testing.assert_array_equal(out[0],p[0])
        np.testing.assert_allclose(out[1:],after[[3,2],:3,3],atol=1e-9)
        after[2,1,3]+=.03
        with self.assertRaises(ValueError):
            transfer(p,[mask],before,after,[(0,1,2)])

    def test_reject_static(self):
        self.pose[2,:,1,3]=1
        with self.assertRaises(ValueError):
            arm(self.pose,self.names,self.recipe)

    def test_reject_overlap(self):
        with self.assertRaises(ValueError):
            transfer(np.zeros((2,3)),np.ones((2,2)),None,None,[(0,1,2)]*2)


if __name__=='__main__':
    unittest.main()
