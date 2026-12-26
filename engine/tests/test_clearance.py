"""Dumbbells that would run into the body: the arms swing out just enough, evenly, and only then."""
import json

import numpy as np
import pytest

import synthetic
from hgpt_engine import clearance as cl
from hgpt_engine import moves
from hgpt_engine.deform import ModelPackage, RigEvaluator
from hgpt_engine.exercise import ExerciseError
from test_moves import HERE, parts  # noqa: F401
from test_tissue import box


def curl(**hang):
    d = json.loads((HERE / "standing_dumbbell_biceps_curl_v1.json").read_text())
    d["keyposes"]["hang"]["arms"]["both"].update(hang)
    return d


@pytest.fixture(scope="module")
def body(parts, tmp_path_factory):  # noqa: F811
    """Hips and thighs as one block that hangs on the pelvis, and a hand's skin that belongs to the arm and must not count."""
    sk = parts[0]
    P0 = sk.fk({})
    hip = np.mean([np.asarray(sk.landmark_world(P0, f"HJC_{s}")) for s in "RL"], axis=0)

    def make(half_width, name):
        A, TA = box(hip + [-half_width, -0.10, -0.35], hip + [half_width, 0.12, 0.12], 14)
        h = P0[sk.side_bone("hand", "R")][:3, 3]
        B, TB = box(h - 0.03, h + 0.03, 3)
        X, T = np.vstack([A, B]), np.vstack([TA, TB + len(A)])
        W = np.zeros((len(X), len(sk.bones)))
        names = list(sk.bones)
        W[:len(A), names.index("pelvis")] = 1
        W[len(A):, names.index(sk.side_bone("hand", "R"))] = 1
        path = tmp_path_factory.mktemp(name) / "pkg"
        synthetic.write_skin(path, sk, X, T, W, name)
        return ModelPackage(path), len(A)
    return make


def run(parts, pkg, d):  # noqa: F811
    sk, ch, legs, bal = parts
    g = moves.generator(sk, d, ch, {}, legs, bal)
    ev = RigEvaluator(pkg)
    before = [g.solve_frame(f)[1] for f in range(d["frame_count"])]
    C = cl.Clearance(pkg, sk, ev, d)
    rec = C.solve(g)
    after = [g.solve_frame(f) for f in range(d["frame_count"])]
    free = np.array([[C.free(s, C.body(b), np.asarray(i[s]["handle"]), np.asarray(i[s]["handle_axis"])) for s in "RL"] for b, i in after])
    return C, g, rec, before, after, free


def test_a_wide_body_makes_the_arms_swing_out_just_enough(parts, body):  # noqa: F811
    pkg, n = body(0.28, "wide")
    C, g, rec, before, after, free = run(parts, pkg, curl())
    assert sum(k.sum() for _, k, _ in C.parts) == n                               # the hand is not part of what stands in the way
    first = min(C.free(s, C.body(after[0][0]), np.asarray(i[s]["handle"]), np.asarray(i[s]["handle_axis"])) for i in before for s in "RL")
    assert first < 0 < rec["largest_swing_deg"] <= cl.MOST_DEG                    # known-bad: as written, the weight is inside
    # clear by the margin (less the rest that is allowed to stay), and not much further out: the first step is measured with the handle held still, the real arm
    # turns it a little, which can leave a few millimetres more than asked for
    assert C.margin - 0.002 < free.min() < C.margin + 0.007
    sw = g.swing[1]
    assert np.abs(np.diff(np.append(sw, sw[0]))).max() < 0.35 * sw.max()          # it comes and goes gradually, over the end of the loop too
    H = np.array([[i[s]["handle"] for s in "RL"] for _, i in after])
    assert np.abs(H[:, 0] * [-1, 1, 1] - H[:, 1]).max() < 1e-6                    # both arms alike
    assert np.allclose(H[0], H[-1]) and len(np.unique(sw[:8].round(6))) == 1    # a hold stands still, and the loop closes


def test_a_slim_body_changes_nothing(parts, body):  # noqa: F811
    pkg, _ = body(0.08, "slim")
    C, g, rec, before, after, free = run(parts, pkg, curl())
    assert rec is None and g.swing is None and free.min() >= C.margin
    assert all(np.array_equal(a[1]["R"]["handle"], b["R"]["handle"]) for a, b in zip(after, before))


def test_a_body_that_no_swing_clears_is_refused(parts, body):  # noqa: F811
    pkg, _ = body(0.60, "wall")
    with pytest.raises(ExerciseError, match="key poses have to change"):
        run(parts, pkg, curl())


def test_the_hump_is_never_below_the_need_and_keeps_a_hold_still():
    need = np.zeros(60)
    need[20:30] = 3.0
    need[24] = 4.0
    h = cl.hump(need)
    assert (h >= need - 1e-12).all() and h.max() <= 4 + 1e-12 and h[50] == 0
    assert np.abs(np.diff(h)).max() < 1.0
    assert np.allclose(cl.hump(np.full(30, 2.0)), 2.0)
    there = np.r_[np.zeros(10, int), np.arange(1, 30), np.full(10, 30), np.arange(29, 0, -1), np.zeros(5, int)]      # hold, go, hold, come back, hold
    h = cl.hump(np.where(there < 6, 3.0, 0.0), same=there)
    assert all(len(np.unique(h[there == p])) == 1 for p in range(31)) and h[0] == pytest.approx(3.0) and h[there == 30].max() == 0
    step = np.abs(np.diff(h, 2)).max()
    assert step < 0.25                                                           # known-bad: a hold that waits for the clock starts with a jerk
    assert cl.hump(np.r_[3.0, np.zeros(59)])[-3] > 0 and cl.hump(np.r_[3.0, np.zeros(59)], loop=False)[-3] == 0


def test_a_swing_keeps_the_arms_length_and_goes_where_it_is_told():
    v = np.array([0.05, -0.60, 0.02])
    for way, axis in ((0, 0), (90, 2)):
        w = cl.swing(np.eye(3), v, way, 10.0) @ v
        assert np.linalg.norm(w) == pytest.approx(np.linalg.norm(v)) and w[axis] > v[axis] + 0.08
        assert np.degrees(np.arccos(w @ v / (v @ v))) == pytest.approx(10.0)
    assert np.array_equal(cl.swing(np.eye(3), v, 0, 0.0), np.eye(3))
