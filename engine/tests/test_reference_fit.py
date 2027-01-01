import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine.reference_fit import apply, fit, flipped, limit_motion, register
try:
    import mathutils.bvhtree
    has_bvh = True
except ImportError:
    has_bvh = False


class TestReferenceFit(unittest.TestCase):
    @unittest.skipUnless(has_bvh,'Blender required')
    def test_shared_contact_limit(self):
        p = np.array([[0.,0,0],[1,0,0],[0,1,0],
                      [.2,.2,.006],[.4,.2,.006],[.2,.4,.014]])
        f = np.array([[0,1,2],[3,4,5]])
        fields = np.array([[0.]*6,[.01,.01,.01,0,0,0]])
        safe, gain = limit_motion([p,p],f,[0,1],[0,1],fields,check_contacts=True)
        self.assertLess(safe[1,:3].max(),.006)
        self.assertTrue(np.all(safe[:,3:] == 0))

    def setUp(self):
        self.p = np.array([[0.,0,0],[1,0,0],[1,1,0],[0,1,0]])
        self.f = np.array([[0,1,2],[0,2,3]])

    def test_alignment(self):
        q = self.p[:,[1,0,2]] * [-2,2,2] + [1,2,3]
        aligned, error = register(q,q,self.p)
        np.testing.assert_allclose(aligned,self.p,atol=1e-12)
        self.assertLess(error.max(),1e-12)
        with self.assertRaises(ValueError):
            register(q,q[:2],self.p[:2])

    def test_protected_and_return(self):
        fields = np.array([[0.,0,0,0],[0,.003,.004,0]])
        for t in [0,.5,1,.5,0]:
            out = apply(self.p,self.f,t,[0,1],fields)
            np.testing.assert_array_equal(out[[0,3]],self.p[[0,3]])
            self.assertAlmostEqual(out[1,2],.003*t)
        with self.assertRaises(ValueError):
            apply(self.p,self.f,.2,[0,0],fields)

    def test_limit(self):
        p = self.p.copy()
        p[2,2] = 1
        d = np.array([[0.,0,0,0],[0,0,-5,0]])
        self.assertTrue(len(flipped(p,apply(p,self.f,1,[0,1],d),self.f)))
        safe, gain = limit_motion([p,p],self.f,[0,1],[0,1],d)
        self.assertLess(gain[2],1)
        self.assertEqual(len(flipped(p,apply(p,self.f,1,[0,1],safe),self.f)),0)

    @unittest.skipUnless(has_bvh,'Blender required')
    def test_retriangulated(self):
        q = np.vstack([self.p,[.5,.5,0]]) + [0,0,.005]
        g = np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4]])
        d, ok = fit(self.p,self.f,q,g,[0,1,1,0])
        np.testing.assert_allclose(d,[0,.005,.005,0],atol=1e-7)
        np.testing.assert_array_equal(ok,[False,True,True,False])
        for bad, faces in [(q,g[:,::-1]),(q+1,g)]:
            with self.assertRaises(ValueError):
                fit(self.p,self.f,bad,faces,np.ones(4))


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestReferenceFit)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise RuntimeError('Reference fitting tests failed')
