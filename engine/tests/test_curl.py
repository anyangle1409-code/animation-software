from pathlib import Path
import json,sys,unittest
import numpy as np

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
from build_curl import chain,rot,phase
from verify_curl import verify


class CurlTests(unittest.TestCase):
    def test_cycle(self):
        v=np.array([phase(i) for i in range(160)])
        np.testing.assert_allclose(v[:80],v[80:])
        np.testing.assert_allclose(v[1:40],v[79:40:-1])
        self.assertTrue(np.all(np.diff(v[:41])>0))
        self.assertAlmostEqual(v[0],0)
        self.assertAlmostEqual(v[40],1)

    def test_mirror_and_length(self):
        recipe=json.loads((root/'recipes/dumbbell_curl.json').read_text())
        for i in range(41):
            pair=[]
            for sign in (-1,1):
                axis,bend,roll=chain(recipe,sign,phase(i))
                r=rot(axis,bend)@rot(np.array([0,-1,0]),roll)
                np.testing.assert_allclose(r.T@r,np.eye(3),atol=1e-12)
                pair.append(r@[sign*.04,-.30,.01])
            np.testing.assert_allclose(pair[0]*[-1,1,1],pair[1])

    def test_missing_collision_log(self):
        with self.assertRaisesRegex(ValueError,'Missing Blender checks'):
            verify(None,None,[])

    def test_wrist_alignment_through_roll(self):
        from build_curl import calibrate
        from verify_curl import alignment_error
        recipe=json.loads((root/'recipes/dumbbell_curl.json').read_text())
        for side in (-1,1):
            arm=np.array([side*.115,-.26,.024])
            grasp=np.array([-side*.035,-.082,0])
            self.assertGreater(alignment_error(arm,grasp),40)
            for i in range(41):
                hinge,bend,roll=chain(recipe,side,phase(i))
                align,grip=calibrate(arm,grasp,np.array([.2,.1,.97]),hinge)
                motion=rot(hinge,bend)@align@rot(arm/np.linalg.norm(arm),roll)
                self.assertLess(alignment_error(motion@arm,motion@grip@grasp),.001)
                self.assertAlmostEqual(np.linalg.det(motion@grip),1.)
