"""Lying on a bench, one weight in both hands, and slivers along a seam."""
import numpy as np
import pytest

import synthetic
from hgpt_engine import seams
from hgpt_engine import meshops as mo
from hgpt_engine.adapter import thorax_of
from hgpt_engine.arm import EVEN_TURN, ArmChain
from hgpt_engine.balance import Balance
from hgpt_engine.girdle import GirdleSolver
from hgpt_engine.legs import LegChain, add_leg_landmarks
from hgpt_engine.solids import DumbbellSolid
from hgpt_engine.support import SINK_M, BenchSolid, LyingBody
from hgpt_engine.two_hands import GIVE, GobletHold, _together
from test_grip import REAL, build as hand_of
from test_legs import leg_skin

BENCH = {"type": "flat_bench", "height": 0.43, "width": 0.28, "length": 1.2, "pad": 0.07}


def test_the_bench_is_a_solid_with_true_distances():
    b = BenchSolid(BENCH)
    assert b.sdf(np.array([[0, 0.6, 0.53], [0, 0.6, 0.40], [0.24, 0.6, 0.40], [0, -0.1, 0.40]])) == pytest.approx([0.10, -0.03, 0.10, 0.10])
    P, T = b.mesh()
    assert np.abs(b.sdf(P)).max() < 0.05 and P[:, 2].min() == pytest.approx(0) and P[:, 2].max() == pytest.approx(0.43)
    assert mo.signed_volume(P, T) > 0


@pytest.mark.parametrize("slope", [-0.1, 0.0, 0.12])
def test_a_body_lies_level_on_its_own_back(slope):
    """Whatever the slope of a person's back, buttocks and upper back both touch the pad, a few millimetres deep, and the feet stay."""
    sk = synthetic.calibrated(half_bone=True)
    X, tris = leg_skin(sk)
    add_leg_landmarks(sk, X, tris)
    up, fw = np.asarray(sk.up, float), np.asarray(sk.forward, float)
    hip = sum(np.asarray(sk.bones[sk.side_bone("thigh", s)].rest[:3, 3]) for s in "RL") / 2
    back = np.array([hip + z * up - (0.1 + slope * z + (0.0 if z < 0.05 or z > 0.35 else -0.03)) * fw for z in np.linspace(-0.05, 0.5, 45)])
    bal = Balance(sk, "male", X)
    B = LyingBody(sk, LegChain(sk), bal, BENCH, {"trunk": back, "head": np.zeros((0, 3))})
    world, heads, D, rep = B.solve({"trunk_lean": -90, "knee_flexion": 85}, None)
    T = D["spine_03"]
    z = (back @ T[:3, :3].T + T[:3, 3]) @ up - (bal.floor + BENCH["height"])
    assert z[:9].min() == pytest.approx(-SINK_M, abs=2e-4) and z[-13:].min() == pytest.approx(-SINK_M, abs=2e-4) and z.min() > -SINK_M - 2e-4
    assert rep["knee_flexion"] == pytest.approx(85, abs=1e-3)
    o, R = B.place()
    assert np.linalg.det(R) == pytest.approx(1) and o @ up == pytest.approx(bal.floor) and (T[:3, :3] @ up) @ R[:, 1] > 0.98


@pytest.fixture(scope="module")
def hold():
    h = {s: hand_of(s) for s in "RL"}
    sk = h["R"].sk
    G = object.__new__(GobletHold)
    G.sk, G.chain, G.solid, G.spec = sk, ArmChain(sk, GirdleSolver(sk, thorax_of(sk)), twist_share=EVEN_TURN), DumbbellSolid(REAL), {}
    G.arm = {}
    G.hand = {s: h[s].hand for s in "RL"}
    up, fw = np.asarray(sk.up, float), np.asarray(sk.forward, float)
    G.aside = np.cross(up, fw)
    gh = [G.chain.side[s]["M"].T @ G.chain.side[s]["gh"] for s in "RL"]
    G.c = (gh[0] + gh[1]) / 2 + 0.24 * fw - 0.16 * up
    G.R = np.column_stack([np.cross(G.aside, up), G.aside, up])
    G.arms = G.solve()
    return G


def test_both_palms_carry_the_weight_without_entering_it(hold):
    for s in "RL":
        r = hold.record[s]
        assert r["deepest_mm"] <= 1000 * GIVE + 1.5 and r["points_touching"] >= 5, r
        assert -10 < r["wrist_extension"] < 80 and 90 < r["elbow_flexion"] < 145, r
    a, b = hold.arms["R"], hold.arms["L"]
    assert all(abs(a[k] - b[k]) < 3 for k in a), "mirrored hands take a mirrored hold"


def test_the_elbow_moves_aside_for_a_broad_trunk(hold):
    """A flank that reaches 2 cm past where the elbow would be: the arm goes round it and both palms still carry the weight."""
    G = object.__new__(GobletHold)
    G.__dict__.update(hold.__dict__)
    reach = lambda s, q: G.chain.reach(s, q["elbow_flexion"], q["elevation"], q["plane"], q["crease"], palm=q["palm"], wrist_extension=q["wrist_extension"])[2]
    G.arm = {}
    for s in "RL":
        e = np.asarray(reach(s, hold.arms[s])["ejc"])
        side = np.sign((e - G.c) @ G.aside)
        wall = side * (e @ G.aside) + 0.02
        G.arm[s] = [(G.sk.side_bone("forearm", s), np.zeros((1, 3)), lambda X, wall=wall, side=side: wall - side * (X @ G.aside))]
    before = {s: G._sunk(s, hold.arms[s]) for s in "RL"}
    G.solve()
    for s in "RL":
        r = G.record[s]
        assert before[s] > 14 and r["arm_in_trunk_mm"] < 2, (before[s], r)
        assert r["deepest_mm"] <= 1000 * GIVE + 1.5 and r["points_touching"] >= 5, r


def test_the_weight_goes_with_the_chest(hold):
    from hgpt_engine.rotations import axis_angle
    sk = hold.sk
    P0 = sk.fk({})
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = axis_angle((1, 0, 0), 25), (0, 0.1, -0.3)
    a, b = hold.track([P0, {k: T @ M for k, M in P0.items()}])
    assert a["centre"] == pytest.approx(hold.c.tolist()) and b["centre"] == pytest.approx((T[:3, :3] @ hold.c + T[:3, 3]).tolist())


def test_fingers_close_side_by_side():
    assert _together({"index": 0.45, "middle": 0.0, "ring": 0.3, "pinky": 0.4}) == pytest.approx({"index": 0.12, "middle": 0.0, "ring": 0.12, "pinky": 0.24})


# ---------------------------------------------------------------------------------------------- slivers along a seam
def sheet(n=25, step=0.004):
    u, v = np.meshgrid(np.arange(n) * step, np.arange(n) * step, indexing="ij")
    P = np.column_stack([u.ravel(), v.ravel(), np.zeros(n * n)])
    q = np.arange(n * n).reshape(n, n)
    T = np.vstack([np.column_stack([q[:-1, :-1].ravel(), q[1:, :-1].ravel(), q[1:, 1:].ravel()]), np.column_stack([q[:-1, :-1].ravel(), q[1:, 1:].ravel(), q[:-1, 1:].ravel()])])
    i, j = q[12, 12], q[12, 13]
    P[j] = P[i] + [0, 0.15 * step, 0]                            # two points of a seam nearly fall together
    return P, T, i, j


def crumpled():
    P, T, i, j = sheet()
    frames = []
    for h in (0.0, 0.0006, 0.0012):
        X = P.copy()
        X[:, 2] = 20 * (X[:, 0] - 0.048) ** 2 * (h / 0.0012)     # the skin bends ...
        X[j, 2] += h                                             # ... and one point of the seam sticks out
        frames.append(X)
    return P, T, j, frames


def test_a_crumpled_sliver_is_found_and_evened_and_nothing_else_moves():
    P, T, j, frames = crumpled()
    old = [X.copy() for X in frames]
    assert len(seams.slivers(P, T, frames)) and not len(seams.slivers(P, T, [P]))
    rec = seams.settle(P, T, frames, np.ones(len(P), bool))
    assert rec["remaining"] == 0 < rec["patches"] and rec["moved_mm_max"] < seams.FAR_MM
    moved = np.max([np.linalg.norm(a - b, axis=1) for a, b in zip(frames, old)], axis=0)
    assert moved[np.linalg.norm(P - P[j], axis=1) > 0.03].max() == 0
    assert abs(frames[2][j, 2] - old[2][j, 2]) > 0.0008


def test_evening_never_leaves_a_spike_in_place_of_a_crumple(monkeypatch):
    P, T, j, frames = crumpled()
    for X in frames:
        X[:, 2] += 1.0
    P[:, 2] += 1.0
    flat = seams.fairing
    monkeypatch.setattr(seams, "fairing", lambda *q: (lambda o, M: (o, 1.003 * M))(*flat(*q)))           # a combination that lifts the patch 3 mm out of the skin
    old, loose = [X.copy() for X in frames], [X.copy() for X in frames]
    rec = seams.settle(P, T, frames, np.ones(len(P), bool))
    assert rec["undone_pointed"] > 0 and rec["patches"] == 0 and all(np.array_equal(a, b) for a, b in zip(frames, old))
    assert seams.settle(P, T, loose, np.ones(len(P), bool), pointed_mm=None)["patches"] > 0              # without the rule the spike would have been taken


def test_points_that_are_not_allowed_stay():
    P, T, j, frames = crumpled()
    old = [X.copy() for X in frames]
    rec = seams.settle(P, T, frames, np.zeros(len(P), bool))
    assert rec["patches"] == 0 and all(np.array_equal(a, b) for a, b in zip(frames, old))


def test_the_same_combination_serves_every_moment():
    P, T, j, _ = crumpled()
    o, M = seams.fairing(P, T, np.array([j]))
    assert M.sum() == pytest.approx(1, abs=1e-6)
    A = np.array([[1.0, 0.2, 0], [0, 0.9, 0.1], [0.3, 0, 1.1]])
    assert M @ (P[o] @ A) == pytest.approx((M @ P[o]) @ A)


def test_long_hair_is_laid_over_the_head_and_not_through_the_pad():
    """A tail hanging down behind a lying head comes to rest on the pad; one that hangs clear of it stays as it is."""
    from hgpt_engine.support import BenchSolid, lay_hair
    rng = np.random.default_rng(1)
    tail = np.array([0, 0.08, 1.60]) + rng.uniform(-1, 1, (400, 3)) * [0.03, 0.03, 0.15] - [0, 0, 0.15]
    root = np.array([0, 0.05, 1.60])
    lie = np.eye(4)
    lie[:3, :3] = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]                                      # flat on the back: up (z) goes along the bench, back (y) goes down
    lie[:3, 3] = [0, -0.8, 0.43 + 0.05]                                                   # the back of the head (y = 0.05) on the pad
    b = BenchSolid({"width": 0.28, "length": 1.2, "height": 0.43, "pad": 0.07})
    depth = lambda G: b.sdf((tail @ (lie @ G)[:3, :3].T) + (lie @ G)[:3, 3]).min()
    G = lay_hair(tail, root, lie, np.array([-1.0, 0, 0]), np.zeros(3), np.eye(3), b.sdf)
    assert depth(np.eye(4)) < -0.030 and -0.0101 <= depth(G) < 0.005
    assert np.allclose(G[:3, :3] @ root + G[:3, 3], root) and np.allclose(G[:3, :3] @ G[:3, :3].T, np.eye(3))
    assert ((tail @ (lie @ G)[:3, :3].T) + (lie @ G)[:3, 3])[:, 1].mean() > 0.8            # beyond the top of the head
    far = lie.copy()
    far[2, 3] += 0.3
    assert lay_hair(tail, root, far, np.array([-1.0, 0, 0]), np.zeros(3), np.eye(3), b.sdf) is None
