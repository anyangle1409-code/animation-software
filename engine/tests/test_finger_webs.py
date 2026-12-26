"""Fingers joined by skin almost to their tips: found on any hand, parted on a copy without moving a single point of the hand's outside."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import finger_webs as fw  # noqa: E402
from hgpt_engine import hidden_fold as hf  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.deform import ModelPackage, triangulate  # noqa: E402

LENGTH, KNUCKLE, PALM = 0.095, 0.085, 0.106           # finger, wrist to the finger joints, wrist to the skin between the fingers
THICK = {"index": 0.0065, "middle": 0.0060, "ring": 0.0048, "pinky": 0.0048}


def hand(folder, sheet):
    """Both hanging hands of the synthetic skeleton; index and middle finger are joined by a sheet of skin that ends ``sheet`` metres above their tips."""
    sk = synthetic.calibrated()
    b = lambda n: sk.bones[sk.side_bone(n, "R")]
    o = b("hand").head
    down = b("middle_03").tail - b("middle_01").head
    down /= np.linalg.norm(down)
    fore = np.array([0, -1.0, 0])
    flat = np.cross(down, fore)
    place = {f: float((b(f"{f}_01").head - o) @ fore) for f in fw.FINGERS}

    def box(U, lo, hi, r):
        c, h = 0.5 * (np.array(lo) + hi), 0.5 * (np.array(hi) - lo) - r
        q = np.abs(U - c) - h
        return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0) - r

    def f(X):
        U = np.stack([(X - o) @ down, (X - o) @ fore, (X - o) @ flat], 1)
        d = box(U, (-0.01, place["pinky"] - 0.006, -0.008), (PALM, place["index"] + 0.006, 0.008), 0.005)
        for q, y in place.items():
            r = THICK[q] if sheet is not None else 0.0048
            t = np.clip(U[:, 0], 0.08, KNUCKLE + LENGTH - r)
            d = np.minimum(d, np.linalg.norm(U - np.stack([t, np.full(len(t), y), np.zeros(len(t))], 1), axis=1) - r)
        if sheet is not None:
            d = np.minimum(d, box(U, (0.08, place["middle"], -0.004), (KNUCKLE + LENGTH - sheet, place["index"], 0.004), 0.001))
        return d
    end = o + down * (KNUCKLE + LENGTH)
    P, T = synthetic.surface_net(f, np.minimum(o, end) - [0.016, 0.040, 0.012], np.maximum(o, end) + [0.016, 0.040, 0.012], 0.0017)
    U = np.stack([(P - o) @ down, (P - o) @ fore], 1)
    ix = {n: i for i, n in enumerate(sk.bones)}
    near = np.stack([np.exp(-((U[:, 1] - place[q]) / 0.006) ** 2) for q in fw.FINGERS], 1)                   # a plain rig: neighbours share the skin between them
    near /= near.sum(1, keepdims=True)
    low = np.clip((U[:, 0] - KNUCKLE) / 0.01 + 0.5, 0, 1)
    seg = np.clip(np.searchsorted([KNUCKLE + 0.045, KNUCKLE + 0.073], U[:, 0]), 0, 2)
    n = len(P)
    P = np.vstack([P, P * [-1.0, 1, 1]])
    T = np.vstack([T, T[:, ::-1] + n])
    W = np.zeros((2 * n, len(ix)))
    for k, s in enumerate("RL"):
        W[k * n: (k + 1) * n, ix[sk.side_bone("hand", s)]] = 1 - low
        for j, q in enumerate(fw.FINGERS):
            for m in range(3):
                W[k * n: (k + 1) * n, ix[sk.side_bone(f"{q}_0{m + 1}", s)]] = low * near[:, j] * (seg == m)
    synthetic.write_skin(folder, sk, P, T, W, "synthetic hands")
    return sk, ModelPackage(folder)


@pytest.fixture(scope="module")
def joined(tmp_path_factory):
    return hand(tmp_path_factory.mktemp("hands") / "joined", 0.008)


def measured(sk, me, bone_index, side):
    fr = fw.frame(sk, side)
    own, tris = fw.hand_part(sk, side, bone_index, me.w_bone, me.w, me.tris)
    return fw.measure((me.co - fr["o"]) @ fr["R"].T, tris, own, fr)


@pytest.mark.parametrize("side", "RL")
def test_joined_fingers_are_measured_against_a_real_web(joined, side):
    sk, pkg = joined
    rows, fingers, _, web = measured(sk, pkg.body, pkg.bone_index, side)
    expected = LENGTH * (1 - 0.5 * fw.FIRST_BONE) * 1000
    assert set(rows) == {"index-middle", "middle-ring", "ring-pinky"}
    assert rows["index-middle"]["joined_below_the_tip_mm"] == pytest.approx(8, abs=1.6)
    assert rows["index-middle"]["web_below_the_tip_mm"] == pytest.approx(expected, abs=1.6)
    assert rows["index-middle"]["beyond_the_web_mm"] == pytest.approx(expected - 8, abs=2.5)
    for p in ("middle-ring", "ring-pinky"):                                       # these end in the palm where they should
        assert rows[p]["beyond_the_web_mm"] < fw.NORMAL_M * 1000 / 2
    x = [fingers[f]["c"][5][0] for f in fw.FINGERS]
    assert all(a > b for a, b in zip(x, x[1:]))                                    # index finger first on both hands


def test_parting_leaves_the_outside_alone_and_gives_each_finger_its_own_skin(joined):
    sk, pkg = joined
    me = pkg.body
    S = hf.Surface(me.co, me.tris, me.tri_loops)
    record, give = fw.parting(sk)(S, pkg, me)
    P, T = np.array(S.P), np.array(S.tris)
    move = np.linalg.norm(P[:me.n] - me.co, axis=1)
    assert move.max() < 5e-5 and (move > 0).mean() < 0.02                          # only points on the edge of the slit give way, by a few hundredths of a millimetre
    for tris in (me.tris, T):
        faces = mo.EdgeFaces(tris)
        assert len(faces.boundary_edges) == 0 and faces.nonmanifold_edges == 0
    assert len(mo.intersecting_triangles(P, T)[0]) == 0
    assert mo.signed_volume(P, T) == pytest.approx(mo.signed_volume(me.co, me.tris), rel=0.004)
    for s in "RL":
        r = record[s]["index-middle"]
        assert r["parted_below_the_tip_mm"]["palm"] == pytest.approx(r["web_below_the_tip_mm"], abs=4)
        assert r["parted_below_the_tip_mm"]["back"] >= r["parted_below_the_tip_mm"]["palm"] - 1
        assert "parted_below_the_tip_mm" not in record[s]["middle-ring"]
    arrays = hf._arrays(pkg, me, S)
    shares = give(pkg, me, arrays, P)
    assert set(shares) == {"R index-middle", "L index-middle"} and all(v["largest_share_taken_from_the_neighbour"] > 0.3 for v in shares.values())
    # below the web nothing of the middle finger's bones is left on the index finger, and the other way round; every point still adds up to one
    val, grp, row = arrays["m0_w_val"], arrays["m0_w_group"], np.repeat(np.arange(len(P)), np.diff(arrays["m0_w_start"]))
    assert np.allclose(np.bincount(row, val, minlength=len(P)), 1, atol=2e-3)
    tris = triangulate(P, arrays["m0_loop_v"], arrays["m0_poly_start"], arrays["m0_poly_total"])[0]
    for s in "RL":
        fr = fw.frame(sk, s)
        Q = (P - fr["o"]) @ fr["R"].T
        tip = -(KNUCKLE + LENGTH) + 0.004
        x = [(sk.bones[sk.side_bone(f"{f}_01", s)].head - fr["o"]) @ fr["R"][0] for f in ("index", "middle")]
        near = (np.abs(Q[:, :2]).max(1) < 0.12)[tris].all(1)
        a, b = fw.two_sides(Q, tris[near], [np.array([k, 0, tip]) for k in x], -(KNUCKLE + 0.040))
        for own, other in ((a, "middle"), (b, "index")):
            assert len(own) > 200
            col = [me.groups.index(sk.side_bone(f"{other}_0{j}", s)) for j in (1, 2, 3)]
            assert val[np.isin(row, own) & np.isin(grp, col)].sum() < 1e-3 * len(own)


def test_hands_with_separate_fingers_are_left_as_they_are(tmp_path):
    sk, pkg = hand(tmp_path / "separate", None)
    me = pkg.body
    for s in "RL":
        rows = measured(sk, me, pkg.bone_index, s)[0]
        assert all(r["beyond_the_web_mm"] < fw.NORMAL_M * 1000 / 2 for r in rows.values())
    S = hf.Surface(me.co, me.tris, me.tri_loops)
    record, give = fw.parting(sk)(S, pkg, me)
    assert give is None and len(S.P) == me.n and np.array_equal(np.array(S.tris), me.tris)
    assert all(record[s]["points_added_along_the_grooves"] == 0 for s in "RL")
