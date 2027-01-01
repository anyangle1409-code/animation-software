"""Offline surface transfer for upright, bilateral presses in metre Y-up space."""
import numpy as np
from scipy.spatial.transform import Rotation


def smooth(x):
    x = np.clip(x, 0, 1)
    return x*x*(3-2*x)


def arm_mask(start, shoulder, elbow, wrist):
    """Derive stable support at the rack. Keep the centre of the trunk locked."""
    length = np.linalg.norm(shoulder-elbow)
    if length < 1e-6 or abs(shoulder[0]) < .1*length:
        raise ValueError('Expected a centred, upright rig')
    side = np.sign(shoulder[0])
    outside = smooth((start[:,0]*side - .60*abs(shoulder[0]))/(.45*length))
    height = smooth((start[:,1]-min(shoulder[1],elbow[1])+.65*length)/(.35*length))
    return outside*height


def transfer_arm(points, mask, original, changed, chain):
    """Transport a posed arm using continuous rotations about shoulder and elbow."""
    upper, fore, hand = chain
    s,e,h = original[list(chain),:3,3]
    length = np.linalg.norm(e-s)
    lower = np.linalg.norm(h-e)
    if min(length,lower) < 1e-6:
        raise ValueError('Degenerate arm')
    def delta(j):
        return changed[j,:3,:3] @ original[j,:3,:3].T
    q = delta(upper)
    t = q.T @ delta(hand)
    expected = np.array([s,s+q@(e-s),s+q@(e-s+t@(h-e))])
    if np.max(abs(expected-changed[list(chain),:3,3])) > 1e-5:
        raise ValueError('Pose is incompatible with two-pivot press transfer')
    radius = np.linalg.norm(points-s,axis=1)
    a = smooth((radius/length-.19)/.61)*mask
    b = smooth((((points-e)@((h-e)/lower))/lower-.03)/.71)
    b *= smooth((radius/length-.54)/.36)*mask
    def turn(p, pivot, matrix, weight):
        angle = Rotation.from_matrix(matrix).as_rotvec()
        return pivot+Rotation.from_rotvec(weight[:,None]*angle).apply(p-pivot)
    return turn(turn(points,e,t,b),s,q,a)


def transfer(p, masks, before, after, chains):
    p = np.asarray(p,float)
    masks = np.asarray(masks,float)
    if (masks.shape != (len(chains),len(p)) or not np.isfinite(masks).all()
            or np.any((masks<0)|(masks>1)) or np.any((masks>0).sum(0)>1)):
        raise ValueError('Expected non-overlapping arm masks')
    out = p.copy()
    for weight,chain in zip(masks,chains):
        ids = np.flatnonzero(weight)
        out[ids] = transfer_arm(p[ids],weight[ids],before,after,chain)
    return out
