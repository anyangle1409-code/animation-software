"""Joints of the fingers found from the skin alone, a digit's real cross-sections, and turning a bone about a point beside its own head."""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import finger_chain as fc  # noqa: E402
from hgpt_engine.grip import CLOSED_HAND, FINGERS, HAND_SKIN, LIMITS, POWER_GRIP, GripSolver, HandSkin, contact_report  # noqa: E402
from hgpt_engine.parallel import Workers  # noqa: E402
from hgpt_engine.solids import DumbbellSolid  # noqa: E402
from test_grip import REAL, build  # noqa: E402

DIGITS = ("thumb",) + FINGERS
NAMES = [f"{d}_{j}" for d in DIGITS for j in (1, 2, 3)]
PLACE = {"index": (0.030, 0.093), "middle": (0.010, 0.102), "ring": (-0.010, 0.095), "pinky": (-0.030, 0.075)}         # across the hand, knuckle to tip
KNUCKLE, WEB = 0.070, 0.085


def smooth_min(a, b, k):
    q = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - q * q * k / 4


def rod(X, a, b, r):
    d = b - a
    t = np.clip((X - a) @ d / (d @ d), 0, 1)
    return np.linalg.norm(X - a - t[:, None] * d, axis=1) - r


@pytest.fixture(scope="module")
def hand():
    """One connected skin: a palm, four fingers and a thumb whose joints are known. (points, triangles, true joints)."""
    true = {}
    for d, (y, L) in PLACE.items():
        for j, s in ((1, 1.0), (2, fc.SHARE[2]), (3, fc.SHARE[3])):
            true[f"{d}_{j}"] = np.array([KNUCKLE + L * (1 - s), y, 0.0])
        true[f"{d}_tip"] = np.array([KNUCKLE + L, y, 0.0])
    a, v = np.array([0.045, 0.058, -0.012]), np.array([0.62, 0.76, -0.18]) / np.linalg.norm([0.62, 0.76, -0.18])
    for k, s in (("thumb_2", 0.0), ("thumb_3", 0.032), ("thumb_tip", 0.058)):
        true[k] = a + v * s

    def f(X):
        q = np.abs(X - [0.030, 0, 0]) - [0.047, 0.033, 0.004]
        d = np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0) - 0.008
        for n in PLACE:
            d = smooth_min(d, rod(X, true[f"{n}_1"], true[f"{n}_tip"] - [0.008, 0, 0], 0.008), 0.004)
        return smooth_min(d, rod(X, np.array([0.012, 0.022, -0.004]), true["thumb_tip"] - v * 0.009, 0.009), 0.006)
    P, T = synthetic.surface_net(f, (-0.035, -0.055, -0.045), (0.185, 0.125, 0.030), 0.0025)
    return P, T, true


def parts(P, true):
    """Strongest segment per point (0 = hand) as a rig would have it."""
    dom = np.zeros(len(P), int)
    for d, (y, _) in PLACE.items():
        own = (P[:, 0] > WEB) & (np.abs(P[:, 1] - y) < 0.0101)
        for j in (1, 2, 3):
            dom[own & (P[:, 0] > true[f"{d}_{j}"][0])] = NAMES.index(f"{d}_{j}") + 1
    v = true["thumb_tip"] - true["thumb_2"]
    s, r = (P - true["thumb_2"]) @ v / np.linalg.norm(v), np.linalg.norm(np.cross(P - true["thumb_2"], v / np.linalg.norm(v)), axis=1)
    dom[(r < 0.0125) & (s > 0.012)] = NAMES.index("thumb_2") + 1
    dom[(r < 0.0125) & (s > 0.032)] = NAMES.index("thumb_3") + 1
    return dom


def test_joints_are_found_in_the_skin_wherever_the_rig_has_them(hand):
    P, T, true = hand
    dom = parts(P, true)
    rig = {k: true[k] + [0.006, 0.007, -0.009] for k in NAMES if k in true}                                     # a rig that is off by 13 mm
    rig["thumb_1"] = np.array([0.02, 0.03, 0.0])
    heads, lines, rec = fc.find(P, T, dom, NAMES, rig)
    for d in FINGERS:
        off = [np.linalg.norm(heads[f"{d}_{j}"] - true[f"{d}_{j}"]) * 1000 for j in (1, 2, 3)]
        assert max(off) < 6.5, (d, off)                                        # along the finger the web only tells the knuckle to within a centimetre
        across = [np.linalg.norm((heads[f"{d}_{j}"] - true[f"{d}_{j}"])[1:]) * 1000 for j in (1, 2, 3)]
        assert max(across) < 1.0, (d, across)                                  # across it the middle of the skin is exact
        assert abs(rec[d]["fold_to_tip_mm"] - 1000 * (true[f"{d}_tip"][0] - WEB)) < 5, rec[d]
        assert fc.FOLD_M[0] * 1000 - 0.1 <= rec[d]["knuckle_to_tip_mm"] - rec[d]["fold_to_tip_mm"] <= fc.FOLD_M[1] * 1000 + 0.1
        assert rec[d]["width_mm"] == pytest.approx(16, abs=1) and min(rec[d]["rig_joints_off_mm"]) > 8
    across = np.cross(heads["thumb_3"] - true["thumb_2"], true["thumb_tip"] - true["thumb_2"]) / np.linalg.norm(true["thumb_tip"] - true["thumb_2"])
    assert np.linalg.norm(across) < 0.0015
    first = np.linalg.norm(heads["thumb_2"] - heads["thumb_1"]) / lines["thumb"].level(heads["thumb_2"])
    assert first == pytest.approx(fc.THUMB_BONE, abs=0.01)


def test_every_point_keeps_its_share_of_the_hand_and_changes_segment_at_the_joints(hand):
    P, T, true = hand
    dom = parts(P, true)
    heads, lines, _ = fc.find(P, T, dom, NAMES, {**{k: true[k] for k in NAMES if k in true}, "thumb_1": np.array([0.02, 0.03, 0.0])})
    W = np.zeros((len(P), len(NAMES) + 1))
    W[np.arange(len(P)), dom] = 1
    new = fc.weights(P, W, heads, lines, NAMES)
    assert new.min() >= 0 and np.abs(new.sum(1) - 1).max() < 1e-9
    f, i = lines["middle"], np.where(np.isin(dom, [NAMES.index(f"middle_{j}") + 1 for j in (1, 2, 3)]))[0]
    s = (f.tip - P[i]) @ f.axis
    for j in (2, 3):
        a, b, x = NAMES.index(f"middle_{j - 1}") + 1, NAMES.index(f"middle_{j}") + 1, f.level(heads[f"middle_{j}"])
        at = np.abs(s - x) < 0.0008
        assert np.abs(new[i[at], a] - new[i[at], b]).max() < 0.35 and new[i[s > x + 0.006]][:, b].max() < 1e-9
    assert (new[P[:, 0] < 0.04][:, [NAMES.index(f"{d}_{j}") + 1 for d in FINGERS for j in (1, 2, 3)]] == 0).all()


def test_a_bone_can_turn_about_a_point_beside_its_own_head():
    """The motion file holds a turn and a shift per bone; posed with them, every digit bone moves exactly as the solver moved the digit."""
    h = build("R")
    m, rng = h.hand, np.random.default_rng(3)
    for k in m.names:
        m.head[k] = m.head[k] + rng.uniform(-0.008, 0.008, 3)
    m.joints = "skin"
    ang = {k: ((14.0, -9.0, 6.0) if k == "thumb_1" else (50.0, 4.0)) if k.endswith("_1") else 35.0 for k in m.names}
    basis, D, sk = m.basis(ang), m.motions(ang), h.sk
    assert all(B.shape == (4, 4) for B in basis.values()) and max(np.linalg.norm(B[:3, 3]) for B in basis.values()) > 0.003
    pose, rest = sk.fk(basis), sk.fk({})
    worst = 0
    for k, b in m.bone.items():
        move = pose[b] @ np.linalg.inv(rest[b])
        p = np.vstack([sk.bones[b].rest[:3, 3], sk.bones[b].rest[:3, 3] + [0.02, 0.01, -0.03]])
        R, t = D[k]
        worst = max(worst, np.abs(m.to_hand(p @ move[:3, :3].T + move[:3, 3]) - (m.to_hand(p) @ R.T + t)).max())
    assert worst < 1e-9


def test_a_digit_is_taken_for_as_wide_and_as_thick_as_it_is():
    h = build("R")
    C, s = h.hand.sections("thumb_2", [0.5])
    assert s[0] * 1000 == pytest.approx([8.4, 6.7], abs=0.5) and np.linalg.norm(np.cross(C[0] - h.hand.head["thumb_2"], h.hand.dir["thumb_2"])) < 0.0007
    G = GripSolver(h.hand, h.solid, {"oval": True})
    flat = lambda z: (np.array([[0, 0, z]]), np.array([0.01]), np.diag([0.01, 0.012, 0.008])[None])
    side = lambda y: (np.array([[0, y, 0]]), np.array([0.01]), np.diag([0.01, 0.012, 0.008])[None])
    assert G._apart(flat(0.0), flat(0.020))[0, 0] == pytest.approx(0.004) and G._apart(side(0.0), side(0.020))[0, 0] == pytest.approx(-0.004)
    v = GripSolver(h.hand, h.solid)._shapes(h.hand.motions({k: ((0, 0, 0) if k == "thumb_1" else (0, 0)) if k.endswith("_1") else 0.0 for k in h.hand.names}), "index")
    assert v[2] is None                                                        # version 0.3 is still there: round digits


def closed(job):
    r, both_ways = job
    h = build("R")
    solid = DumbbellSolid({**REAL, "handle_radius": r})
    G = GripSolver(h.hand, solid, {**POWER_GRIP, "thumb_last": both_ways})       # the slower search is tried on the real handle's size only
    rep, X, dh, dp = G.result(G.solve())
    ev = types.SimpleNamespace(pose=lambda basis: h.sk.fk({n: np.asarray(B)[:3, :3] for n, B in basis.items()}))
    skin = HandSkin(h.pkg, ev, h.hand, solid, h.V, CLOSED_HAND).solve(rep, how="weights")[2]
    return rep, contact_report(h.hand, dh, dp), skin


def test_the_closing_hand_wraps_every_finger_round_handles_of_any_size():
    """The thinner the handle the further every finger closes, on all of them each segment presses on the handle, and the skin gives way in front of it."""
    sizes = (0.0125, 0.016, 0.022)
    with Workers(3) as ex:
        out = list(ex.map(closed, [(r, r == 0.016) for r in sizes]))
    total = np.array([[sum(rep["joint_angles"][f"{d}_{j}"] for j in ("mcp", "pip", "dip")) for d in FINGERS] for rep, _, _ in out])
    assert (np.diff(total, axis=0) < -5).all() and total[1].min() > 140, total
    for rep, c, skin in out:
        assert c["deepest_mm"] < 5 and c["nearest_head_mm"] > 3, c                                            # the bones press the flesh this far ...
        assert skin["too_deep"] == 0 and skin["deepest_mm"] <= 2.0 and skin["crossings"] == 0, skin        # ... and the skin's points lie on the metal (this palm is too coarse to judge what lies between them)
        assert all(-4 < c["segments"][f"{d}_{j}"] < 0.5 for d in FINGERS for j in (1, 2, 3)), c["segments"]
        for k, v in rep["joint_angles"].items():
            lim = LIMITS.get(k) or LIMITS.get(k.split("_")[-1])
            assert lim is None or lim[0] - 1e-6 <= v <= lim[1] + 1e-6, (k, v)


def test_presets_name_only_settings_that_exist():
    h = build("R")
    assert set(POWER_GRIP) <= set(GripSolver(h.hand, h.solid).o) and set(CLOSED_HAND) <= set(HAND_SKIN)
