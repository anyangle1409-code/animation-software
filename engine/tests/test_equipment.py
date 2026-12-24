"""Dumbbell solids, the grip and equipment checks: known-good and known-bad examples."""
import math
import types

import numpy as np
import pytest

from hgpt_engine.coverage import FAST, FULL
from hgpt_engine.equipment_checks import check_equipment, equipment_pose
from hgpt_engine.press import dumbbell_axes
from hgpt_engine.rotations import axis_angle, to_quat_wxyz
from hgpt_engine.solids import DumbbellSolid, classify, surface_distance

REAL = {"shape": "hex", "handle_radius": 0.016, "clear_length": 0.135, "head_length": 0.083, "head_circumradius": 0.0694}
N = 24


def test_solid_distance_is_exact_outside_and_negative_inside():
    s = DumbbellSolid(REAL)
    assert s.total == pytest.approx(0.301)
    P = np.array([[0.016, 0, 0], [0.026, 0, 0], [0, 0, 0], [0, 0, 0.1505], [0, 0, 0.1605], [0, 0.0694 * math.cos(math.pi / 6), 0.1]])
    assert np.allclose(s.sdf(P), [0, 0.010, -0.016, 0, 0.010, 0], atol=1e-9)
    # against its own triangle mesh, by brute force
    V, T = s.mesh(180)
    rng = np.random.default_rng(1)
    Q = rng.uniform([-.09, -.09, -.17], [.09, .09, .17], (60, 3))
    from hgpt_engine.meshops import closest_on_triangles
    d = np.array([np.linalg.norm(closest_on_triangles(np.repeat(q[None], len(T), 0), V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]) - q, axis=1).min() for q in Q])
    assert np.abs(np.abs(s.sdf(Q)) - d)[s.sdf(Q) > 0].max() < 2e-4


def test_contact_classes():
    assert classify([0.01, 0.001, -0.001, -0.003, -0.005]).tolist() == [0, 1, 1, 2, 3]


DIGITS = ("thumb", "index", "middle", "ring", "pinky")


def stage(hand_radius=0.0165, body_at=(0, 0.5, 0), bad_frame=None, bad=None, spin=0.0):
    """A hand made of rings of points round the handle of each dumbbell, plus one far body point."""
    names = [f"{b}_{s}" for s in "lr" for b in ("hand", *[f"{d}_0{j}" for d in DIGITS for j in (1, 2, 3)])] + ["torso"]
    index = {n: i for i, n in enumerate(names)}
    a = np.linspace(0, 2 * np.pi, 8, endpoint=False)
    P, B = [], []
    for s, x in (("l", -0.25), ("r", 0.25)):
        for k, n in enumerate(names):
            if n.endswith("_" + s):
                z = 0.055 * (k % 16 - 7.5) / 8
                P.append(np.column_stack([x + z + 0 * a, hand_radius * np.cos(a), 1.5 + hand_radius * np.sin(a)]))
                B += [index[n]] * len(a)
    P.append(np.array([body_at]) + [0, 0, 1.5])
    B.append(index["torso"])
    X0, B = np.vstack(P), np.array(B)
    body = types.SimpleNamespace(n=len(X0), w_bone=B[:, None], w=np.ones((len(B), 1)), name="skin")

    def positions(t, mesh=None):
        X = X0.copy()
        if bad and abs(t - bad_frame) < 1e-9:
            X = bad(X, B, index)
        return X

    def pose(t):
        out = {}
        for s, x in (("l", -0.25), ("r", 0.25)):
            M = np.eye(4)
            M[:3, 3] = [x, 0, 1.4]
            out["hand_" + s] = M
        return out
    pkg = types.SimpleNamespace(bone_index=index, meta={"name": "rings"})
    sk = types.SimpleNamespace(side_bone=lambda b, s: b + ("_l" if s == "R" else "_r"))
    st = types.SimpleNamespace(body=body, pkg=pkg, sk=sk, n=N, positions=positions, pose=pose, recorded={"skin": 1}, basis=lambda t: {})
    eq = {}
    for s, x in (("R", -0.25), ("L", 0.25)):
        fr = []
        for f in range(N):
            R = axis_angle((1, 0, 0), spin * f) @ dumbbell_axes((1.0, 0, 0), (0, 0, 1.0))
            fr.append({"centre": [x, 0, 1.5], "axis": [1.0, 0, 0], "rotation": to_quat_wxyz(R)})
        eq[s] = {"definition": dict(REAL), "frames": fr}
    return st, {"equipment": eq}


def level(cl, id, side=None):
    r = [q for q in cl.rows if q["id"] == id and (side is None or q["side"] == side)]
    order = {"fail": 2, "warn": 1, "ok": 0}
    return max(r, key=lambda q: order[q["level"]])


def test_a_closed_hand_on_the_handle_passes():
    cl, _ = check_equipment(*stage())
    assert all(r["level"] == "ok" for r in cl.rows), [r["id"] for r in cl.rows if r["level"] != "ok"]
    assert cl.summary()["coverage"] == "COMPLETE"


def sink(X, B, index):
    X = X.copy()
    m = B == index["middle_02_l"]
    X[m, 1:] = [0, 1.5] + (X[m, 1:] - [0, 1.5]) * 0.6                 # middle finger 6.6 mm into the metal
    return X


def test_a_finger_in_the_metal_is_found_in_one_unsampled_frame():
    st, m = stage(bad_frame=9, bad=sink)
    fast, _ = check_equipment(st, m, mode=FAST, step=4)
    full, _ = check_equipment(st, m, mode=FULL)
    assert level(fast, "grip.too_deep")["level"] == "ok" and not level(fast, "grip.too_deep")["coverage"]["complete"]      # missed, and says so
    r = level(full, "grip.too_deep", "right")
    assert r["level"] == "fail" and r["frame"] == 9 and r["value"] == pytest.approx(6.1) and "8 skin points more than 4 mm inside" in r["note"]
    assert level(full, "grip.too_deep", "left")["level"] == "ok"


def test_distance_of_a_triangle_counts_everywhere_and_not_only_at_its_corners():
    s = DumbbellSolid(REAL)
    a = np.radians([0, 45, 90])
    ring = 0.0165 * np.column_stack([np.cos(a), np.sin(a), 0 * a])                            # three corners half a millimetre outside the handle
    X = np.vstack([ring, ring + [0, 0, 0.004], [[0.5, 0, 0], [0.5, 0.01, 0], [0.5, 0, 0.01]]])
    T = np.array([[0, 1, 2], [3, 4, 5], [6, 7, 8]])
    d, at = surface_distance(s.sdf, X, T, place=True)
    deep = 0.016 - 0.0165 * math.cos(math.pi / 4)                                             # the middle of the long edge
    assert s.sdf(X).min() == pytest.approx(0.0005) and d[:2] == pytest.approx([-deep, -deep], abs=5e-5)
    assert at[0] == pytest.approx([0.5, 0, 0.5], abs=0.03) and d[2] == pytest.approx(s.sdf(X[6:]).min())


def test_metal_between_the_skin_points_is_found_at_the_hand_and_at_the_body():
    """No point is inside in either example; v0.2 and the first v0.3 check looked at points only and would have passed both."""
    st, m = stage()
    st.body.tris = np.zeros((0, 3), int)
    X = st.positions(0)
    k = np.where(st.body.w_bone[:, 0] == st.pkg.bone_index["middle_02_l"])[0]
    st.body.tris = k[[0, 1, 2]][None]
    r = level(check_equipment(st, m)[0], "grip.too_deep", "right")
    assert r["level"] == "fail" and r["value"] == pytest.approx(16 - 16.5 * math.cos(math.pi / 4), abs=0.05) and "0 skin points more than 4 mm inside" in r["note"]
    st.body.tris = k[[0, 1, 1]][None]                                                          # a short edge: 0.8 mm, soft skin
    assert level(check_equipment(st, m)[0], "grip.too_deep", "right")["level"] == "ok"

    # hair or cloth as one large triangle right through a dumbbell head
    c = X[k].mean(0) + [0.10, 0, 0]
    veil = types.SimpleNamespace(name="veil", n=3, tris=np.array([[0, 1, 2]]), at=c + 0.12 * np.array([[0, 1.0, 0], [0, -0.5, 0.87], [0, -0.5, -0.87]]))
    body = st.positions
    st.positions = lambda t, mesh=None: veil.at if mesh is veil else body(t)
    r = level(check_equipment(st, m, extra=[veil])[0], "equipment.body", "right")
    assert DumbbellSolid(REAL).sdf(np.roll(veil.at - X[k].mean(0), -1, axis=1)).min() > 0.04 and r["level"] == "fail" and r["value"] < -20


def test_hand_in_the_head_and_body_in_the_head_are_told_apart():
    def into_head(X, B, index):
        X = X.copy()
        X[B == index["index_02_r"]] = [0.25 + 0.075, 0.02, 1.5]
        return X
    cl, _ = check_equipment(*stage(bad_frame=5, bad=into_head))
    assert level(cl, "grip.heads", "left")["level"] == "fail" and level(cl, "equipment.body")["level"] == "ok"

    def body_in(X, B, index):
        X = X.copy()
        X[B == index["torso"]] = [-0.25 - 0.1, 0.0, 1.5]
        return X
    cl, _ = check_equipment(*stage(bad_frame=5, bad=body_in))
    assert level(cl, "equipment.body", "right")["level"] == "fail" and level(cl, "grip.heads")["level"] == "ok"


def test_open_hand_slipping_handle_and_touching_dumbbells_are_found():
    cl, _ = check_equipment(*stage(hand_radius=0.022))
    assert level(cl, "grip.contact")["level"] == "fail"
    cl, _ = check_equipment(*stage(spin=1.0))
    assert level(cl, "equipment.slip")["level"] == "fail"
    st, m = stage()
    for s, x in (("R", -0.14), ("L", 0.14)):
        for q in m["equipment"][s]["frames"]:
            q["centre"][0] = x
    cl, _ = check_equipment(st, m)
    assert level(cl, "equipment.pair")["level"] == "fail"


def test_a_thumb_that_stands_away_and_a_hand_that_does_not_close_are_found():
    good, _ = check_equipment(*stage())
    assert level(good, "grip.closed")["value"] == pytest.approx(45) and level(good, "grip.thumb")["value"] == pytest.approx(0.5, abs=1e-6)

    def away(by):
        def f(X, B, index):
            X = X.copy()
            m = np.isin(B, [index["thumb_02_l"], index["thumb_03_l"]])
            X[m, 1:] = [0, 1.5] + (X[m, 1:] - [0, 1.5]) * (0.016 + by) / 0.0165
            return X
        return f
    for by, lv in ((0.012, "warn"), (0.020, "fail")):
        cl, _ = check_equipment(*stage(bad_frame=7, bad=away(by)))
        r = level(cl, "grip.thumb", "right")
        assert r["level"] == lv and r["frame"] == 7 and r["value"] == pytest.approx(1000 * by) and level(cl, "grip.thumb", "left")["level"] == "ok"
        assert level(cl, "grip.contact")["level"] == "ok"                                   # the older check looks at the four fingers only

    st, m = stage(bad_frame=7, bad=away(0.020))                                              # 20 mm from the handle, but its end lies on the index finger: a closed fist
    i, k = (np.where(st.body.w_bone[:, 0] == st.pkg.bone_index[b])[0] for b in ("thumb_03_l", "index_02_l"))
    X0 = st.positions(7)
    st.body.tris = np.array([[a, b, c] for q in (i, k) for a, b, c in zip(q, np.roll(q, 1), np.roll(q, 2))])
    old = st.positions

    def resting(t, mesh=None):
        X = old(t).copy()
        X[k, 0] = X[i, 0] - 0.001                                                             # finger ring 1 mm beside the thumb's ring, same radius
        X[k, 1:] = X[i, 1:]
        return X
    st.positions = resting
    r = level(check_equipment(st, m)[0], "grip.thumb", "right")
    assert np.abs(X0[i, 1:] - [0, 1.5]).max() > 0.03 and r["level"] == "ok" and r["value"] == pytest.approx(1.0, abs=0.01)
    # the same hand from a source in which three bones share the skin of the thumb and none has half of it: nothing may be overlooked
    n, one = len(st.body.w), st.body.w_bone
    st.body.w_bone, st.body.w = np.repeat(one, 3, 1), np.tile([1.0, 0, 0], (n, 1))
    st.body.w_bone[i], st.body.w[i] = [st.pkg.bone_index[f"thumb_0{j}_l"] for j in (1, 2, 3)], [0.44, 0.10, 0.46]
    assert level(check_equipment(st, m)[0], "grip.thumb", "right")["value"] == pytest.approx(1.0, abs=0.01)

    def hook(X, B, index):                                                                   # everything on the upper half: the handle would fall out
        X = X.copy()
        m = B != index["torso"]
        a = np.radians(10) + np.abs(np.arctan2(X[m, 2] - 1.5, X[m, 1])) * 160 / 180
        X[m, 1:] = 0.0165 * np.column_stack([np.cos(a), np.sin(a)]) + [0, 1.5]
        return X
    cl, _ = check_equipment(*stage(bad_frame=3, bad=hook))
    assert level(cl, "grip.closed")["level"] == "fail" and level(cl, "grip.closed")["value"] == pytest.approx(200) and level(cl, "grip.contact")["level"] == "ok"


def test_equipment_that_runs_late_is_found():
    """A one-frame timing offset between hand and dumbbell shows up as slip."""
    st, m = stage()
    path = lambda f: np.array([0, 0, 0.01 * f])
    still = st.pose

    def moving(t):
        P = {k: v.copy() for k, v in still(t).items()}
        for v in P.values():
            v[:3, 3] += path(t)
        return P
    st.pose = moving
    st.positions = lambda t, mesh=None, base=st.positions: base(t) + path(t)
    for s in "RL":
        for f, q in enumerate(m["equipment"][s]["frames"]):
            q["centre"] = (np.array(q["centre"]) + path(f)).tolist()
    assert level(check_equipment(st, m)[0], "equipment.slip")["level"] == "ok"
    for s in "RL":
        fr = m["equipment"][s]["frames"]
        c = [q["centre"] for q in fr]
        for f, q in enumerate(fr):
            q["centre"] = c[max(f - 1, 0)]
    assert level(check_equipment(st, m)[0], "equipment.slip")["level"] == "fail"


def test_half_frames_interpolate_rotation_on_the_sphere():
    e = {"frames": [{"centre": [0, 0, 0], "axis": [1, 0, 0], "rotation": [1, 0, 0, 0]},
                    {"centre": [0, 0, 1], "axis": [1, 0, 0], "rotation": to_quat_wxyz(axis_angle((0, 0, 1), 90))}]}
    c, R = equipment_pose(e, 0.5)
    assert np.allclose(c, [0, 0, .5]) and np.allclose(R, axis_angle((0, 0, 1), 45), atol=1e-9)
