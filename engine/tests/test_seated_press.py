import unittest
import numpy as np
from hgpt_engine.seated_press import ChairPose, ramp


class SeatedPressTests(unittest.TestCase):
    def setUp(self):
        self.h=np.array([[-.1,1.,0],[.1,1.,0]])
        self.k=self.h-[0,.45,0]
        self.pose=ChairPose(self.h,self.k,[0,0],.55)

    def test_contacts_and_upper_body(self):
        feet=self.h-[0,1,0]
        hands=self.h+[0,1,.14]
        np.testing.assert_allclose(self.pose.apply(feet),feet+[0,0,.45])
        np.testing.assert_allclose(self.pose.apply(hands),hands-[0,.45,0])
        np.testing.assert_allclose(self.pose.apply(self.k),self.k+[0,0,.45])

    def test_leg_lengths_and_motion_guard(self):
        w=np.tile(np.eye(4),(10,1,1))
        w[::5,:3,3]=self.h
        w[1::5,:3,3]=self.k
        w[2::5,:3,3]=self.k-[0,.45,0]
        legs=[range(5),range(5,10)]
        out=self.pose.skeleton(w,legs)
        for j in [0,1,5,6]:
            self.assertAlmostEqual(np.linalg.norm(out[j,:3,3]-out[j+1,:3,3]),.45)
        w[1,2,3]+=.02
        with self.assertRaises(ValueError):
            self.pose.skeleton(w,legs)

    def test_impossible_pose(self):
        with self.assertRaises(ValueError):
            ChairPose(self.h,self.k,[0,0],1.2)

    def test_bend_monotone(self):
        values=ramp(np.linspace(-10,190,1000),21,163)
        self.assertTrue(np.all(np.diff(values)>=0))
        np.testing.assert_allclose(values[[0,-1]],[0,1])
