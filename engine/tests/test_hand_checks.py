"""A finger that stops at the front of the handle, a finger or thumb that turns beside itself, and a thumb joined to the wrong place are found (needs scipy)."""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import equipment_checks as ec, hand_checks as hc  # noqa: E402
from hgpt_engine.grip import FINGERS  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402
from test_grip import REAL, build  # noqa: E402


# ---------------------------------------------------------------------------------------------- one finger at a time
PLACE = {"index": 0.033, "middle": 0.011, "ring": -0.011, "pinky": -0.033}


def held(cover, palm=(170.0, 290.0)):
    """A hand of five strips round the handle along Z: how many degrees each finger reaches round it from 40 degrees on, and where the palm lies."""
    sk = synthetic.calibrated()
    b = lambda n: sk.side_bone(n, "R")
    V, T, bone = [], [], []

    def strip(z0, z1, a0, a1, names):
        a, z = np.radians(np.arange(a0, a1 + 1, 4.0)), np.arange(z0, z1 + 1e-9, 0.003)
        n, m, k = len(a), len(z), sum(map(len, V))
        V.append(np.array([[0.0165 * np.cos(q), 0.0165 * np.sin(q), h] for q in a for h in z]))
        i = k + np.arange(n * m).reshape(n, m)
        T.append(np.column_stack([i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel()]))
        T.append(np.column_stack([i[:-1, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()]))
        bone.extend(names[min(int(j * len(names) / n), len(names) - 1)] for j in range(n) for _ in range(m))
    for f, z in PLACE.items():                                   # the finger comes from the palm's end at 290 degrees and closes towards 170
        strip(z - 0.009, z + 0.009, palm[1] - 360, palm[1] - 360 + cover[f], [b(f"{f}_0{j}") for j in (1, 2, 3)])
    strip(-0.045, 0.045, palm[0], palm[1], [b("hand")])
    V, T = np.vstack(V), np.vstack(T)
    order = sorted(sk.bones)
    ix = {n: i for i, n in enumerate(order)}
    body = types.SimpleNamespace(w_bone=np.array([[ix[n]] for n in bone]), w=np.ones((len(V), 1)), tris=T, n=len(V))
    stage = types.SimpleNamespace(sk=sk, body=body, pkg=types.SimpleNamespace(order=order, bone_index=ix))
    motion = {"equipment": {"R": {"definition": REAL, "frames": [{"centre": [0, 0, 0], "rotation": [1, 0, 0, 0]}]}}}
    pose = {b(f"{f}_01"): np.block([[np.eye(3), np.array([[0], [-0.02], [z]])], [np.zeros((1, 3)), np.ones((1, 1))]]) for f, z in PLACE.items()}
    return stage, motion, V, pose


def test_an_open_finger_is_not_hidden_by_its_neighbours():
    stage, motion, V, pose = held({"index": 220, "middle": 220, "ring": 60, "pinky": 220})
    C = hc.Closure(stage, motion)
    r = C((0.0, V, pose))["R"]
    assert all(r[f] < 40 for f in ("index", "middle", "pinky")), r
    assert r["ring"] == pytest.approx(360 - 120 - 60, abs=8), "180 degrees of the handle are open at this finger"
    whole = ec.open_part(V, C.hands["R"]["hand"], C.tris["R"], C.solids["R"])
    assert whole < 40, "the measure of the whole hand cannot see it"
    assert hc.LIMITS["open"] == (120.0, 180.0)


def test_a_palm_beside_the_handle_does_not_count_as_support():
    stage, motion, V, pose = held({f: 220 for f in FINGERS})
    C = hc.Closure(stage, motion)
    assert C((0.0, V, pose))["R"]["palm"] == 100
    out = V.copy()
    palm = C.hands["R"]["palm"] & (V[:, 2] < 0)
    out[palm, :2] *= 1.5                                         # the palm stands 8 mm away along half of its width
    assert 40 < C((0.0, out, pose))["R"]["palm"] < 60


# ---------------------------------------------------------------------------------------------- joints
def test_the_axis_of_a_turn_is_found():
    rng = np.random.default_rng(1)
    for _ in range(20):
        n, p, c = rng.normal(size=3), rng.uniform(-1, 1, 3), rng.uniform(-1, 1, 3)
        n /= np.linalg.norm(n)
        a = rng.uniform(20, 179.9)
        R = axis_angle(n, a)
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = R, p - R @ p
        x = hc.turning_axis(M, c)
        assert np.allclose(x, p + ((c - p) @ n) * n, atol=1e-6)
    M[:3, :3] = axis_angle(n, 10)
    assert hc.turning_axis(M, c) is None, "a turn too small to tell its axis"


def posed(h, ang):
    zero = {k: ((0, 0, 0) if k == "thumb_1" else (0, 0)) if k.endswith("_1") else 0.0 for k in h.hand.names}
    return h.sk.fk(h.hand.basis({**zero, **ang}))


def of(h):
    H = hc.Hand.__new__(hc.Hand)
    H.sk, H.side, H.pose0, H.h, H.A = h.sk, "R", h.sk.fk({}), h.hand, h.hand.H.T @ h.hand.M
    return H


def test_a_finger_that_turns_beside_itself_is_found():
    h = build("R")
    H = of(h)
    pose = posed(h, {**{f"{f}_1": (50.0, 0.0) for f in FINGERS}, **{f"{f}_{j}": 40.0 for f in (*FINGERS, "thumb") for j in (2, 3)}})
    off = H.joints_off(pose)
    assert all(v is not None and v[0] < 0.01 for v in off.values()), off
    side = np.cross(h.hand.axis["ring_2"], h.hand.dir["ring_2"])
    h.hand.head["ring_2"] = h.hand.head["ring_2"] + 0.008 * side / np.linalg.norm(side)                   # the skin's middle lies 8 mm beside the rig's joint
    off = H.joints_off(pose)
    assert off["ring"][1] == 2 and off["ring"][0] == pytest.approx(8, abs=0.05) and off["middle"][0] < 0.01
    assert all(v is None for v in H.joints_off(posed(h, {})).values()), "a hand that does not bend says nothing about its joints"


def test_the_bend_of_a_finger_is_the_sum_of_its_joints():
    h = build("R")
    H = of(h)
    rest = H.bend(posed(h, {}))
    b = H.bend(posed(h, {"index_1": (60.0, 0.0), "index_2": 80.0, "index_3": 40.0, "ring_1": (20.0, 0.0)}))
    assert b["index"] - rest["index"] == pytest.approx(180, abs=1.0) and b["ring"] - rest["ring"] == pytest.approx(20, abs=1.0) and b["middle"] == pytest.approx(rest["middle"], abs=1e-6)


def test_scanned_hands_are_only_used_where_they_were_measured():
    assert hc.expected_bend("index", 10) == pytest.approx(48.2 + 105.5 + 65.6) and hc.expected_bend("middle", 60) == pytest.approx(34.5 + 48.1 + 46.3)
    assert hc.expected_bend("index", 60) < hc.expected_bend("index", 32) < hc.expected_bend("index", 10)
    assert hc.expected_bend("ring", 32) is None and hc.expected_bend("pinky", 32) is None


# ---------------------------------------------------------------------------------------------- the root of the thumb
def rod(X, a, b, r):
    d = b - a
    t = np.clip((X - a) @ d / (d @ d), 0, 1)
    return np.linalg.norm(X - a - t[:, None] * d, axis=1) - r


@pytest.mark.parametrize("beside", [False, True])
def test_the_thumb_is_followed_over_its_skin_to_where_it_is_joined(beside):
    """A flat hand with a thumb that leaves it at a known place; in the second case it also lies against the palm's side without being joined there."""
    root, tip = np.array([0.02, 0.034, 0.0]), np.array([0.02, 0.095, 0.0])
    if beside:
        root, tip = np.array([0.0, 0.034, 0.0]), np.array([0.068, 0.056, 0.0])

    def f(X):
        q = np.abs(X - [0.03, 0, 0]) - [0.047, 0.031, 0.004]
        d = np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0) - 0.008
        t = rod(X, root - 0.2 * (tip - root), tip, 0.009)
        k = 0.004
        q = np.maximum(k - np.abs(d - t), 0) / k
        return np.minimum(d, t) - q * q * k / 4
    P, T = synthetic.surface_net(f, (-0.035, -0.055, -0.03), (0.10, 0.12, 0.03), 0.0025)
    v = (tip - root) / np.linalg.norm(tip - root)
    s = (P - root) @ v
    own = np.where((np.linalg.norm(P - root - s[:, None] * v, axis=1) < 0.0115) & (s > 0.6 * np.linalg.norm(tip - root)))[0]
    c, length = hc.tube_root(P, T, own)
    from_axis = np.linalg.norm(np.cross(c - root, v))
    assert from_axis < 0.004, "the middle of the tube, although the skin turns into the palm on one side first"
    free = np.linalg.norm(c - tip) + 0.009                       # from the end of the rounded tip; the way over the skin first goes round the tip, 5 mm more
    assert length == pytest.approx(free + 0.005, abs=0.005)
    joined = 0.030 if beside else np.linalg.norm(tip - root) + 0.009 - 0.005                             # where the lower side of the tube meets the edge of the hand
    assert free == pytest.approx(joined, abs=0.008)
