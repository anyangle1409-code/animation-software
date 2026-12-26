"""Skin round knee and hip turns about the joint.

Known-good: a round leg whose skin is handed over at a joint 75 mm too low, as in the real rigs. Known-bad: plain averaging of the two bones, which sinks towards the
joint; the tests show that it does and that this module does not.
"""
from types import SimpleNamespace as NS

import numpy as np
import pytest

import synthetic
from hgpt_engine import joints, legs
from hgpt_engine.rotations import axis_angle
from test_legs import KNEECAP, leg_skin


class Mesh(NS):
    @property
    def n(self):
        return len(self.w)


def plain(M, mesh, X):
    """Average of what the bones give, bones without a share left out."""
    Y = np.einsum("nbij,nj->nbi", M[mesh.w_bone][..., :3], X) + M[mesh.w_bone][..., 3]
    return np.einsum("nb,nbi->ni", mesh.w, Y)


@pytest.fixture(scope="module", params=["_l", "_r"])
def leg(request):
    sk = synthetic.calibrated(right_suffix=request.param)
    X, T = leg_skin(sk)
    legs.add_leg_landmarks(sk, X, T)
    order = list(sk.order)
    i = {n: k for k, n in enumerate(order)}
    rest, right = sk.fk({}), X @ np.asarray(sk.anatomical_right, float) > 0
    w_bone, w = np.zeros((len(X), 3), int), np.zeros((len(X), 3))
    for s in "RL":
        m = right if s == "R" else ~right
        thigh, shin = sk.side_bone("thigh", s), sk.side_bone("shin", s)
        low, top = rest[shin][2, 3], rest[thigh][2, 3]
        q = np.clip((low + 0.05 - X[m, 2]) / 0.10, 0, 1)                         # the rig's own hand-over, round its own low joint
        p = np.clip((X[m, 2] - top + 0.03) / 0.06, 0, 1) * (1 - q)               # pelvis above the hip
        w_bone[m] = [i[thigh], i[shin], i[sk.bones[thigh].parent]]
        w[m] = np.column_stack([1 - q - p, q, p])
    head = X[:, 2] > 1.5
    w_bone[head], w[head] = 0, [1, 0, 0]
    mesh = Mesh(w_bone=w_bone, w=w)
    pkg = NS(bone_index=i)
    return sk, X, mesh, joints.LegSkin(pkg, sk, mesh, X), i


def bent(leg, s, deg, about="KJC"):
    """Skin matrices with the shin (or the whole leg) turned about the knee (hip), backwards (forwards)."""
    sk, X, mesh, L, i = leg
    rest, side = sk.fk({}), np.cross(np.asarray(sk.up, float), np.asarray(sk.forward, float))
    M = np.repeat(np.eye(4)[None, :3], len(i), 0)
    c = np.asarray(sk.landmark_world(rest, f"{about}_{s}"))
    R = axis_angle(side, deg)
    down = np.asarray(R) @ -np.asarray(sk.up, float) @ np.asarray(sk.forward, float)
    if (down > 0) != (about == "HJC"):
        R = np.asarray(R).T
    for b in (("shin",) if about == "KJC" else ("thigh", "shin")):
        M[i[sk.side_bone(b, s)]] = np.column_stack([R, c - np.asarray(R) @ c])
    return M, c


def test_standing_is_untouched_and_the_shares_still_add_up(leg):
    sk, X, mesh, L, i = leg
    new = Mesh(w_bone=L.w_bone, w=L.w)
    I = np.repeat(np.eye(4)[None, :3], len(i), 0)
    assert np.abs(L.w.sum(1) - mesh.w.sum(1)).max() < 1e-12 and L.w.min() >= 0
    assert np.abs(L.positions(I, X, plain(I, new, X)) - X).max() < 1e-12


def test_the_hand_over_is_moved_to_the_knee(leg):
    sk, X, mesh, L, i = leg
    for s in "RL":
        shin = L.W[sk.side_bone("shin", s)]
        thigh = L.W[sk.side_bone("thigh", s)]
        k = np.where((np.abs(shin - thigh) < 0.1) & (shin + thigh > 0.9))[0]
        assert len(k) and np.abs(X[k, 2] - KNEECAP).max() < 0.012                # half and half at the knee, not at the rig's joint 75 mm lower
        old = np.where(mesh.w_bone == i[sk.side_bone("shin", s)], mesh.w, 0).sum(1)
        assert np.abs(X[np.abs(old - 0.5) < 0.1, 2] - KNEECAP).min() > 0.05


@pytest.mark.parametrize("s", ["R", "L"])
@pytest.mark.parametrize("deg", [40, 108])
def test_a_bent_knee_keeps_its_distance_from_the_joint(leg, s, deg):
    sk, X, mesh, L, i = leg
    M, c = bent(leg, s, deg)
    new = Mesh(w_bone=L.w_bone, w=L.w)
    averaged = plain(M, new, X)
    Y = L.positions(M, X, averaged)
    k = L.knee[s][np.abs(X[L.knee[s], 2] - c[2]) < 0.03]
    d = lambda P: np.linalg.norm(P[k] - c, axis=1)
    assert len(k) > 50 and np.abs(d(Y) - d(X)).max() < 1e-9
    assert (d(X) - d(averaged)).max() > (0.003 if deg == 40 else 0.02)           # known-bad: the average of two bones sinks in
    far = np.setdiff1d(np.arange(len(X)), np.concatenate([L.knee[s], L.hip]))
    assert np.abs(Y[far] - averaged[far]).max() < 1e-12                          # and nothing else is touched


def test_a_raised_thigh_keeps_the_hips_distance_and_the_other_leg_stands(leg):
    sk, X, mesh, L, i = leg
    M, c = bent(leg, "R", 80, "HJC")
    new = Mesh(w_bone=L.w_bone, w=L.w)
    Y = L.positions(M, X, plain(M, new, X))
    right = X @ np.asarray(sk.anatomical_right, float) > 0
    k = L.hip[right[L.hip]]
    assert len(k) > 50 and np.abs(np.linalg.norm(Y[k] - c, axis=1) - np.linalg.norm(X[k] - c, axis=1)).max() < 1e-9
    assert np.abs(Y[~right] - X[~right]).max() < 1e-12


def test_a_mesh_that_does_not_reach_the_legs_passes_through(leg):
    sk, X, mesh, L, i = leg
    hair = Mesh(w_bone=np.zeros((4, 2), int), w=np.tile([1.0, 0.0], (4, 1)))
    P = np.random.default_rng(1).normal(size=(4, 3))
    H = joints.LegSkin(NS(bone_index=i), sk, hair, P)
    M, _ = bent(leg, "R", 100)
    assert not H.moved.any() and np.array_equal(H.positions(M, P, P), P)


def test_half_a_turn_has_no_axis():
    R = np.diag([1.0, -1.0, -1.0])
    with pytest.raises(ValueError):
        joints.rotation_vector(R)
    assert np.allclose(joints.rotation_vector(np.asarray(axis_angle([0, 0, 1], 90))), [0, 0, np.pi / 2])
