import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.movement_lab import (TRIALS, controls, align, unit, knee_target,
                                      waist_weights, pose)


def skeleton():
    # Synthetic asymmetric fixture. No private geometry or node order assumed.
    names,parents,points = [],{},[]
    def add(name,parent,x,y,z):
        if parent:
            parents[len(names)] = names.index(parent)
        names.append(name)
        points.append([x,y,z])
    add('root',None,0,0,0)
    add('pelvis','root',0,.97,0)
    add('spine_01','pelvis',0,1.05,0)
    add('spine_02','spine_01',0,1.2,0)
    add('spine_03','spine_02',0,1.3,0)
    add('neck','spine_03',0,1.48,0)
    add('head','neck',0,1.58,0)
    for side,x in [('_r',.088),('_l',-.08)]:
        add('thigh'+side,'pelvis',x,.91,0)
        add('shin'+side,'thigh'+side,x*1.3,.51,.02)
        add('foot'+side,'shin'+side,x*2,.09,0)
        add('toe'+side,'foot'+side,x*2,.02,.14)
        add('clavicle'+side,'spine_03',x,1.46,0)
        add('scapula'+side,'clavicle'+side,x*2,1.45,-.04)
        add('upperarm'+side,'scapula'+side,x*2.6,1.43,0)
        add('forearm'+side,'upperarm'+side,x*4,1.16,0)
        add('hand'+side,'forearm'+side,x*6,.95,.03)
        add('finger'+side,'hand'+side,x*6.5,.83,.04)
    return SimpleNamespace(names=names,index={n:i for i,n in enumerate(names)},
                           parent=parents,order=range(len(names)),p=np.array(points))


class MovementLab(unittest.TestCase):
    def setUp(self):
        self.r = skeleton()

    def test_rotation(self):
        a,b = np.array([1.,2,0]),np.array([0.,1,2])
        np.testing.assert_allclose(align(a,b)@unit(a),unit(b),atol=1e-9)

    def test_reject_degenerate_geometry(self):
        a = np.array([1.,0,0])
        for bad in (-a,a*0):
            with self.assertRaises(ValueError):
                align(a,bad)
        with self.assertRaises(ValueError):
            knee_target(a*0,a*3,np.roll(a,1),1,1)

    def test_reject_bad_controls(self):
        for kwargs in [dict(yaw=np.nan),dict(shift=2),dict(unknown=1),
                       dict(hinge=.7,squat=.8),dict(single=-1,reach=.5)]:
            with self.assertRaises(ValueError):
                pose(self.r,**kwargs)

    def test_all_actions_close(self):
        for name in TRIALS:
            for start,end in zip(pose(self.r,**controls(name,0)),pose(self.r,**controls(name,1))):
                np.testing.assert_allclose(start,end,atol=1e-10)

    def test_planted_feet_and_lengths(self):
        r = self.r
        for name in TRIALS:
            for t in [.125,.25,.5,.75,.875]:
                m,p = pose(r,**controls(name,t))
                np.testing.assert_allclose(np.linalg.det(m),1,atol=1e-10)
                for i,parent in r.parent.items():
                    if r.names[i]=='pelvis':
                        continue
                    self.assertAlmostEqual(np.linalg.norm(p[i]-p[parent]),
                                           np.linalg.norm(r.p[i]-r.p[parent]))
                    if r.names[i].startswith(('foot','toe')):
                        np.testing.assert_allclose(p[i],r.p[i],atol=1e-9)

    def test_alternating_reach(self):
        r = self.r
        for t,side in [(.25,'l'),(.75,'r')]:
            _,p = pose(r,**controls('diagonal',t))
            self.assertGreater(p[r.index['hand_'+side],1],1.16)

    def test_garment_mask(self):
        r = self.r
        w = np.array([[1.,0,0,0]]*3)
        j = np.array([[r.index[k],0,0,0] for k in ('pelvis','thigh_l','hand_l')])
        new,weights = waist_weights(r,np.array([[0,1.02,0]]*3),j,w)
        np.testing.assert_allclose(weights.sum(1),1)
        np.testing.assert_allclose(weights[0],weights[1])
        np.testing.assert_array_equal(new[2],j[2])
        np.testing.assert_array_equal(w[:,0],1)

    def test_incompatible_rigs(self):
        from hgpt_engine.movement_lab import Rig
        self.r.meshes = [1]
        Rig.validate_profile(self.r)
        self.r.parent[self.r.index['hand_l']] = self.r.index['neck']
        with self.assertRaisesRegex(ValueError,'hand_l'):
            Rig.validate_profile(self.r)
