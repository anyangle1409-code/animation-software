"""Run with Blender for surface queries, or Python for partition checks."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine.region_fit import regional_fit, skin_regions

try:
    import mathutils.bvhtree
    has_bvh = True
except ImportError:
    has_bvh = False


class TestRegions(unittest.TestCase):
    @unittest.skipUnless(has_bvh,'Requires Blender')
    def test_round_trip_job(self):
        from tools.fit_references import solve
        job = dict(poses=np.array([self.p]*3), faces=self.f, weights=self.w,
                   keys=np.array([0,1]), progress=np.array([0.,1.,0.]),
                   shared_reference=True, max_alignment_m=.001,
                   skin_joints=np.array([[0,1]]*4), skin_weights=self.mix.T,
                   joint_groups=np.array([[1,-1]]))
        for j in range(2):
            job[f'points_{j}'] = self.p + [0,0,.003*(j+1)]
            job[f'triangles_{j}'] = self.f
            for r in range(2):
                job[f'anchors_{j}_{r}'] = job[f'rig_{j}_{r}'] = self.p
        draft = solve(job)
        np.testing.assert_allclose(draft['coverage'],np.ones((2,2)))
        np.testing.assert_allclose(draft['offsets'],np.outer([.003,.006],self.w),
                                   atol=1e-7)
        with self.assertRaises(ValueError):
            solve(dict(job,regions=self.mix))

    @unittest.skipUnless(has_bvh,'Requires Blender')
    def test_shared_reference_preserves_blend(self):
        shared = [self.patches[0]]*2
        d, ok, residual = regional_fit(
            self.p,self.f,self.w,self.mix,shared,.001,shared=True)
        np.testing.assert_allclose(d,self.w*.002,atol=1e-7)
        self.assertEqual(ok.shape, (2,4))
        self.assertLess(residual.max(), 1e-10)

    @unittest.skipUnless(has_bvh,'Requires Blender')
    def test_shared_reference_rejects_empty_region(self):
        points, triangles, anchors, rig = self.patches[0]
        patches = [(points+1,triangles,anchors,rig),self.patches[1]]
        with self.assertRaisesRegex(ValueError,'no nearby reference faces'):
            regional_fit(self.p,self.f,self.w,self.mix,patches,.001,shared=True)

    def test_weights(self):
        ids = [[0,1,2],[2,0,1],[1,2,0]]
        w = [[75,25,0],[255,0,0],[0,0,255]]
        mix = skin_regions(ids, w, [[1],[2]])
        np.testing.assert_allclose(mix, [[.75,0,1],[.25,0,0],[0,1,0]])
        with self.assertRaises(ValueError):
            skin_regions(ids, w, [[1,2],[2]])
        with self.assertRaises(ValueError):
            skin_regions(ids, np.zeros_like(w), [[1]])

    def setUp(self):
        self.p = np.array([[0.,0,0],[1,0,0],[1,1,0],[0,1,0]])
        self.f = np.array([[0,1,2],[0,2,3]])
        self.w = np.array([0.,1.,1.,.5])
        self.mix = np.array([[1,.75,.25,0],[0,.25,.75,1]])
        self.patches = []
        for z, scale in [(.002,1),(.006,2)]:
            def transform(x):
                return x[:,[1,0,2]] * [-scale,scale,scale] + [scale,0,1]
            self.patches.append((transform(self.p+[0,0,z]), self.f,
                                 transform(self.p), self.p))

    def test_bad_partition(self):
        for bad in (self.mix*.9, self.mix*-1, self.mix[:1]):
            with self.assertRaises(ValueError):
                regional_fit(self.p,self.f,self.w,bad,self.patches,.001)

    def test_poor_registration(self):
        self.patches[0][2][0,2] += .05
        with self.assertRaisesRegex(ValueError,'registration tolerance'):
            regional_fit(self.p,self.f,self.w,self.mix,self.patches,.001)

    @unittest.skipUnless(has_bvh,'Requires Blender')
    def test_blend_and_lock(self):
        d, valid, residual = regional_fit(
            self.p,self.f,self.w,self.mix,self.patches,.001)
        np.testing.assert_allclose(d,[0,.003,.005,.003],atol=1e-7)
        self.assertFalse(valid[:,0].any())
        self.assertLess(residual.max(),1e-10)

    @unittest.skipUnless(has_bvh,'Requires Blender')
    def test_missing_share_is_not_amplified(self):
        q, _, anchors, rig = self.patches[1]
        self.patches[1] = q, self.f[1:], anchors, rig
        d, valid, _ = regional_fit(
            self.p,self.f,self.w,self.mix,self.patches,.001)
        self.assertFalse(valid[1,1])
        self.assertAlmostEqual(d[1],.0015)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestRegions)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise RuntimeError('Region tests failed')
