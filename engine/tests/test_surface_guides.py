"""Run in Blender to include the full job and contact tests."""
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine.reference_fit import apply, limit_motion, flipped
from hgpt_engine.surface_guides import guide_shift, matched_guides, combine
try:
    import mathutils.bvhtree
    has_bvh = True
except ImportError:
    has_bvh = False


class TestGuides(unittest.TestCase):
    def setUp(self):
        self.p = np.array([[0.,0,0],[1,0,0],[1,1,0],[0,1,0]])
        self.f = np.array([[0,1,2],[0,2,3]])
        self.zones = np.array([[1,1,0,0],[0,0,1,1]],bool)
        self.d = np.array([.006,0.,0.])

    def test_match(self):
        p, f = self.p, self.f
        ids, target = matched_guides(p,f,self.zones,1,[p,p+self.d],f)
        np.testing.assert_array_equal(ids,[0,2])
        np.testing.assert_allclose(target[1],p[ids]+self.d)
        with self.assertRaises(ValueError):
            matched_guides(p,f,self.zones,1,[p],f[::-1])
        with self.assertRaises(ValueError):
            matched_guides(p,f,np.ones_like(self.zones),1,[p],f)

    def test_mask_and_budget(self):
        weights = np.array([0.,.5,1.,1.])
        shift = guide_shift(self.p,weights,[1,2],self.p[[1,2]]+self.d,.05)
        self.assertGreater(shift[1,0],.002)
        np.testing.assert_array_equal(shift[0],np.zeros(3))
        result = combine(shift,np.full(4,.012),np.tile([0,0,1],(4,1)),weights)
        self.assertTrue(np.all(np.linalg.norm(result,axis=1)<=.012*weights+1e-12))
        for ids in [[0],[1,1],[-1]]:
            with self.assertRaises(ValueError):
                guide_shift(self.p,weights,ids,self.p[ids],.05)
        with self.assertRaises(ValueError):
            guide_shift(self.p,weights,[1],self.p[[1]]+.1,.05)

    def test_inversion_and_loop(self):
        p, f = self.p, self.f
        d = np.zeros((2,4,3))
        d[1,1,0] = -1.2
        safe, gain = limit_motion([p,p,p],f,[0,1,0],[0,1],d)
        self.assertLess(gain[1],1.)
        self.assertFalse(len(flipped(p,apply(p,f,1,[0,1],safe),f)))
        np.testing.assert_array_equal(apply(p,f,0,[0,1],safe),p)

    @unittest.skipUnless(has_bvh,'Requires Blender')
    def test_jobs(self):
        from tools.fit_references import solve
        p, f = self.p, self.f
        args = dict(poses=np.array([p,p,p]),faces=f,weights=np.ones(4),
                    keys=np.array([0,1]),progress=np.array([0,1,0]),
                    max_alignment_m=.001,guide_width_m=.05)
        for j in range(2):
            args[f'points_{j}']=p
            args[f'triangles_{j}']=f
            args[f'anchors_{j}']=args[f'rig_{j}']=p
        target = np.array([p,p+self.d])
        auto = solve(dict(args,guide_rest=p,guide_zones=self.zones,
                          guides_per_zone=np.array(1),aligned_keys=target,aligned_faces=f))
        manual = solve(dict(args,guide_indices=np.array([0,2]),guide_targets=target[:,[0,2]]))
        np.testing.assert_allclose(auto['offsets'],manual['offsets'])
        self.assertLess(auto['guide_error_m'].max(),.0001)
        with self.assertRaises(ValueError):
            solve(args)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestGuides)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise RuntimeError('Surface guide tests failed')
