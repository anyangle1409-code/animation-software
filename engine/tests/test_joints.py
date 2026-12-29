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
    k = k[(X[k] - c) @ np.asarray(sk.forward, float) > 0]         # behind the joint thigh and calf meet: the next test
    d = lambda P: np.linalg.norm(P[k] - c, axis=1)
    assert len(k) > 50 and np.abs(d(Y) - d(X)).max() < 1e-9
    assert (d(X) - d(averaged)).max() > (0.003 if deg == 40 else 0.02)           # known-bad: the average of two bones sinks in
    far = np.setdiff1d(np.arange(len(X)), np.concatenate([L.knee[s], L.hip, L.back[s]]))
    assert np.abs(Y[far] - averaged[far]).max() < 1e-12                          # and nothing else is touched


def test_a_raised_thigh_keeps_the_hips_distance_and_the_other_leg_stands(leg):
    sk, X, mesh, L, i = leg
    M, c = bent(leg, "R", 80, "HJC")
    new = Mesh(w_bone=L.w_bone, w=L.w)
    Y = L.positions(M, X, plain(M, new, X))
    right = X @ np.asarray(sk.anatomical_right, float) > 0
    fold = L.groin["R"][0]
    k = np.setdiff1d(L.hip[right[L.hip]], fold)                  # in the groin belly and thigh meet: checked below
    assert len(k) > 50 and np.abs(np.linalg.norm(Y[k] - c, axis=1) - np.linalg.norm(X[k] - c, axis=1)).max() < 1e-9
    other = ~right & ~np.isin(np.arange(len(X)), fold)
    assert np.abs(Y[other] - X[other]).max() < 1e-12
    k, along, part = L.groin["R"]
    up, R = np.asarray(sk.up, float), M[i[sk.side_bone("thigh", "R")]][:, :3]
    n, h = up + R @ up, up - R @ up
    full = (part > 0.999) & ((Y[k] - c) @ h / np.linalg.norm(h) > 0.03)
    over = lambda Q: (-np.sign(along) * ((Q[k] - c) @ n) / np.linalg.norm(n))[full].max()
    assert full.sum() > 20 and over(Y) < 1e-6, "neither belly nor thigh crosses the plane between them"


@pytest.mark.parametrize("s", ["R", "L"])
def test_thigh_and_calf_meet_behind_a_deeply_bent_knee(leg, s):
    """Neither passes through the other; without the rule they do, by centimetres. A slightly bent knee is left alone."""
    sk, X, mesh, L, i = leg
    M = bent(leg, s, 115)[0]
    a, b = M[i[sk.side_bone("thigh", s)]], M[i[sk.side_bone("shin", s)]]
    c, t, R = L.at[s]["knee"], L.axis[s], a[:, :3].T @ b[:, :3]
    n = t + R @ t
    n, h = n / np.linalg.norm(n), (t - R @ t) / np.linalg.norm(t - R @ t)
    k = L.back[s]
    good = L.positions(M, X, plain(M, L, X))
    over = lambda Y: (-np.sign(L.along[k]) * ((Y[k] - c) @ n))[(Y[k] - c) @ h > 0.03].max()
    keep, joints.MEET_FROM = joints.MEET_FROM, (9.0, 10.0)       # the rule switched off
    try:
        bad = L.positions(M, X, plain(M, L, X))
    finally:
        joints.MEET_FROM = keep
    assert over(good) < 1e-6 and over(bad) > 0.02, (over(good), over(bad))
    Y = np.random.default_rng(1).normal(0, 0.1, (50, 3)) + c
    assert (joints.meet(Y, c, t, axis_angle([1, 0, 0], 20), np.linspace(-0.1, 0.1, 50)) == Y).all()


def test_the_waist_follows_the_trunk_when_the_hips_bend(leg):
    """A rig whose thighs hold skin of the waist, as in the real fixtures: belly and lower back stay with the pelvis, the legs keep their skin."""
    sk, X, mesh, L, i = leg
    up, rest = np.asarray(sk.up, float), sk.fk({})
    thigh = [i[sk.side_bone("thigh", s)] for s in "RL"]
    pelvis = i[sk.bones[sk.side_bone("thigh", "R")].parent]
    w = mesh.w.copy()
    mid = (np.asarray(sk.landmark_world(rest, "HJC_R")) + sk.landmark_world(rest, "HJC_L")) / 2
    q = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    ring = np.vstack([mid + np.column_stack([0.16 * np.cos(q), 0.11 * np.sin(q), np.full(40, h)]) for h in np.linspace(0.12, 0.25, 6)])
    X = np.vstack([X, ring])                                     # a waist above the legs, two fifths of it held by the thighs: the fault
    waist = np.arange(len(X)) >= mesh.n
    w = np.vstack([w, np.tile([0.4, 0.0, 0.6], (len(ring), 1))])
    first = np.where(ring @ np.asarray(sk.anatomical_right, float) > 0, thigh[0], thigh[1])
    B = np.vstack([mesh.w_bone, np.column_stack([first, first, np.full(len(ring), pelvis)])])
    z = (X - mid) @ up
    bad = Mesh(w_bone=B, w=w)
    G = joints.LegSkin(NS(bone_index=i), sk, bad, X)
    held = np.where(np.isin(G.w_bone, thigh), G.w, 0).sum(1)
    assert held[waist].max() < 1e-9 and np.allclose(G.w.sum(1), 1) and (held <= np.where(np.isin(bad.w_bone, thigh), bad.w, 0).sum(1) + 1e-9)[z > -0.05].all()
    M = np.repeat(np.eye(4)[None, :3], len(i), 0)                 # pelvis and trunk stand, both thighs come forward
    side = np.cross(up, np.asarray(sk.forward, float))
    for s in "RL":
        c, R = np.asarray(sk.landmark_world(rest, f"HJC_{s}")), np.asarray(axis_angle(side, -80))
        for b in ("thigh", "shin"):
            M[i[sk.side_bone(b, s)]] = np.column_stack([R, c - R @ c])
    good, before = G.positions(M, X, plain(M, G, X)), plain(M, bad, X)
    assert np.linalg.norm(good - X, axis=1)[waist].max() < 1e-6
    assert np.linalg.norm(before - X, axis=1)[waist].max() > 0.03, "without the rule the waist is dragged along"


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
