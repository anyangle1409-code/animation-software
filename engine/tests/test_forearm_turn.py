"""The forearm turns with the hand: nothing twists at the wrist, the skin turns evenly, and the dumbbell points where the exercise says."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine.arm import EVEN_TURN, ArmChain  # noqa: E402
from hgpt_engine.carrier import Carrier  # noqa: E402
from hgpt_engine.deform import ModelPackage, apply, blend_matrices, skin_matrices  # noqa: E402
from hgpt_engine.girdle import GirdleSolver  # noqa: E402
from hgpt_engine.ik import solve_pose  # noqa: E402
from hgpt_engine.ownership import make_evaluator  # noqa: E402
from hgpt_engine.press import ExerciseError, ExerciseGenerator2, load_definition, validate_definition  # noqa: E402
from hgpt_engine.rotations import unit  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PRESS = ROOT / "exercises" / "standing_dumbbell_shoulder_press_v3.json"


def grip(slant, turned):
    """A handle that lies slanted across the palm and turned about the fingers, as it differs from hand to hand."""
    e = unit(np.array([np.tan(np.radians(slant)), 1.0, np.tan(np.radians(turned))]))
    return {"handle_axis_hand": e.tolist(), "handle_centre_hand": [0.07, 0.0, -0.035], "finger_basis": {}}


@pytest.fixture(scope="module")
def girdle():
    sk = synthetic.calibrated(half_bone=True)
    return sk, GirdleSolver(sk, thorax_of(sk))


@pytest.fixture(scope="module")
def chain(girdle):
    return ArmChain(*girdle, grip={"R": grip(12, 20), "L": grip(3, -8)}, twist_share=EVEN_TURN)


def turn(sk, rest, P, bone, side):
    """How far a bone turned about the forearm's line, relative to the forearm (degrees)."""
    D = lambda n: P[n][:3, :3] @ np.linalg.inv(rest[n][:3, :3])
    R = D(sk.side_bone("forearm", side)).T @ D(sk.side_bone(bone, side))
    f = unit(sk.landmark_world(rest, f"WJC_{side}") - sk.landmark_world(rest, f"EJC_{side}"))
    w = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    return float(np.degrees(2 * np.arctan2(w @ f, 1 + np.trace(R))))


def test_the_dumbbell_points_where_the_exercise_says_whatever_the_hand(chain):
    for s in "RL":
        for flexion, want in ((102, 20.0), (55, 0.0), (10, 35.0)):
            _, _, q = chain.pose(s, flexion=flexion, flare=10, wrist_extension=12, handle_yaw=want)
            e = np.array(q["handle_axis"])                       # model frame: faces -Y; the thumb end points to the midline and back
            inward = e[0] * (1 if s == "R" else -1)
            assert abs(e[2]) < 1e-6 and np.degrees(np.arctan2(e[1], inward)) == pytest.approx(want, abs=1e-3)
            assert abs(q["wrist_deviation"]) < 15
    with pytest.raises(ValueError):
        ArmChain(chain.sk, chain.girdle).pose("R", flexion=90, handle_yaw=20)


def test_the_whole_turn_happens_in_the_forearm_and_none_at_the_wrist(girdle, chain):
    sk, g = girdle
    old = ArmChain(sk, g, grip=chain.grip)                       # version 0.3: one skin bone with 0.6 of the turn
    for s in "RL":
        for flexion in (100, 50, 10):
            got = {}
            for name, c in (("even", chain), ("old", old)):
                w, h, q = c.pose(s, flexion=flexion, flare=20, handle_yaw=20)
                _, P = solve_pose(sk, w, h)
                got[name] = {b: turn(sk, c.rest, P, b, s) for b in ("forearm_tw0", "forearm_tw1", "hand")} | {"info": q["turn_of_the_hand"] if name == "even" else None}
            e, o = got["even"], got["old"]
            assert e["forearm_tw1"] == pytest.approx(e["hand"], abs=1.0) and e["forearm_tw0"] == pytest.approx(e["hand"] / 2, abs=0.5)        # bending the wrist adds a little to the hand's
            assert abs(e["info"]) == pytest.approx(abs(e["forearm_tw1"]), abs=1e-6)
            assert abs(o["hand"] - o["forearm_tw1"]) > 0.3 * abs(o["hand"]) and o["forearm_tw0"] == pytest.approx(0, abs=1e-9)
    w, h, q = chain.pose("R", flexion=30, flare=0, palm_yaw=0, level_handle=False)
    assert np.isfinite(q["turn_of_the_hand"])


def test_the_new_exercise_file_replaces_the_palm_by_the_dumbbell(chain):
    d = load_definition(PRESS)
    assert all("handle_yaw" in k["both"] and "palm_yaw" not in k["both"] for k in d["keyposes"].values())
    G = ExerciseGenerator2(chain.sk, d, chain)
    q = [G.solve_frame(f)[1] for f in (0, 24, 39)]
    e = np.array([[i[s]["handle_axis"] for s in "RL"] for i in q])
    assert np.abs(e[:, 0] * [-1, 1, 1] - e[:, 1]).max() < 1e-6, "both dumbbells are mirror images although the hands hold them differently"
    assert np.abs(e - e[0]).max() < 1e-6, "and they do not turn in space during the press"
    bad = json.loads(PRESS.read_text())
    del bad["keyposes"]["rack"]["both"]["handle_yaw"]
    assert any("handle_yaw" in m for m in validate_definition(bad))


def test_the_skin_of_the_forearm_turns_evenly_from_elbow_to_wrist(tmp_path, girdle):
    sk, g = girdle
    synthetic.upper_body(tmp_path / "body", sk=sk)
    pkg = ModelPackage(tmp_path / "body")
    me, ev = pkg.body, make_evaluator(pkg, {})
    rest, P0 = me.with_keys({}), sk.fk({})
    c = ArmChain(sk, g, twist_share=EVEN_TURN)
    w, h, q = c.pose("R", flexion=95, flare=20, palm_yaw=70, level_handle=False)
    basis, _ = solve_pose(sk, w, h)
    P = ev.pose(basis)
    e, f = sk.landmark_world(P0, "EJC_R"), sk.landmark_world(P0, "WJC_R") - sk.landmark_world(P0, "EJC_R")
    t = (rest - e) @ f / (f @ f)
    b = pkg.bone_index[sk.side_bone("forearm", "R")]
    arm = (me.w * (me.w_bone == b)).sum(1) > 0.99
    own = (t < 0.25).astype(float)                               # solved flesh down to a quarter of the forearm
    C = Carrier(pkg, ev, sk, {}, lambda m: own, turn=EVEN_TURN)
    m = C.of(me)["mesh"]
    assert np.abs(m.w.sum(1) - 1).max() < 1e-9 and np.abs(C.positions(me, ev.pose({})) - rest).max() < 1e-9
    assert np.array_equal(m.w[own == 1][:, :me.w.shape[1]], me.w[own == 1]) and C.of(me)["turned"][arm & (t > 0.3)].all()
    X = apply(blend_matrices(m, skin_matrices(pkg, P)), rest)
    F = P[sk.side_bone("forearm", "R")] @ np.linalg.inv(P0[sk.side_bone("forearm", "R")])
    Y = (X - F[:3, 3]) @ F[:3, :3]                               # seen from the forearm bone, in the resting posture
    n = unit(f)
    flat = lambda V: V - ((V - e) @ n)[:, None] * n - e
    A, B = flat(rest), flat(Y)
    got = np.degrees(np.arctan2(np.cross(A, B) @ n, (A * B).sum(1)))
    whole = turn(sk, P0, P, "hand", "R")
    assert abs(whole) > 30
    for lo in np.arange(0.3, 0.95, 0.1):
        i = arm & (t >= lo) & (t < lo + 0.1)
        want = whole * C.share_of_turn(t[i])
        assert i.sum() > 20 and np.abs(got[i] - want).max() < 0.05 * abs(whole), f"level {lo:.1f}"
    r = np.linalg.norm(B[arm], axis=1) / np.linalg.norm(A[arm], axis=1)
    assert r.min() > 0.95, "and it does not wring thin"
    s = C.share_of_turn(np.linspace(0, 1.1, 200))
    assert s[0] == 0 and s[-1] == 1 and (np.diff(s) >= 0).all() and np.diff(s).max() < 1.05 * (1.1 / 199) / 0.68
