"""The upper back follows arms that are raised high: how far, where, and what it must leave alone."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

import synthetic
from hgpt_engine import body_checks as bc
from hgpt_engine import moves
from hgpt_engine.adapter import thorax_of
from hgpt_engine.arm import EVEN_TURN, ArmChain
from hgpt_engine.balance import Balance
from hgpt_engine.exercise import poses_from_motion
from hgpt_engine.girdle import GirdleSolver
from hgpt_engine.legs import LegChain, add_leg_landmarks
from hgpt_engine.press import ExerciseError, ExerciseGenerator2, load_definition
from hgpt_engine.rotations import rotation_angle
from hgpt_engine.upper_back import UpperBack
from test_legs import leg_skin

EX = Path(__file__).resolve().parent.parent / "exercises"
HANDLE = {"handle_centre_hand": [0.07, 0.0, -0.03], "handle_axis_hand": [0.0, 1.0, 0.0]}


@pytest.fixture(scope="module")
def parts():
    sk = synthetic.calibrated(half_bone=True)
    X, tris = leg_skin(sk)
    add_leg_landmarks(sk, X, tris)
    ch = ArmChain(sk, GirdleSolver(sk, thorax_of(sk)), twist_share=EVEN_TURN, grip={s: HANDLE for s in "RL"})
    return sk, ch, LegChain(sk), Balance(sk, "male", X)


@pytest.fixture(scope="module")
def presses(parts):
    """The same press with a chest that follows the arms and with one that stays as it is."""
    sk, ch = parts[:2]
    d = load_definition(EX / "standing_dumbbell_shoulder_press_v4.json")
    d["frame_count"], d["timeline"] = 14, [{"name": "rack_1", "from": 0, "to": 0, "start": "rack", "end": "rack"}, {"name": "press_1", "from": 1, "to": 12, "start": "rack", "end": "lockout", "easing": "minimum_jerk"},
                                           {"name": "lockout_1", "from": 13, "to": 13, "start": "lockout", "end": "lockout"}]
    still = copy.deepcopy(d)
    still["modules"]["upper_back"] = "still"
    return d, ExerciseGenerator2(sk, d, ch).generate(), ExerciseGenerator2(sk, still, ch).generate()


def test_the_back_starts_softly_at_shoulder_height_and_then_goes_in_step(parts):
    U = UpperBack(parts[0])
    e = np.linspace(0, 180, 1801)
    v = np.array([U.share(x) for x in e])
    a, b = U.rule["onset_deg"]
    assert np.all(v[e <= a] == 0) and U.share(U.rule["full_at_deg"]) == pytest.approx(1)
    slope = np.diff(v) / np.diff(e)
    assert slope.min() >= 0 and np.abs(np.diff(slope)).max() < 1e-4, "no kink"
    assert np.ptp(slope[e[:-1] > b]) < 1e-9, "above the soft start the back follows the arm evenly"
    assert U.bend([170, 20]) == pytest.approx(U.bend([170, 170]) / 2), "one raised arm bends it half as far"


def test_chest_and_neck_share_the_bend_and_the_face_stays_level(parts):
    sk = parts[0]
    U = UpperBack(sk)
    B, rest, up = U.movement(10.0), sk.fk({}), np.asarray(sk.up, float)
    back = lambda b: np.degrees(np.arctan2(-(B[b][:3, :3] @ up) @ sk.forward, (B[b][:3, :3] @ up) @ up))
    assert back("spine_03") == pytest.approx(10 * U.rule["chest_share"]) and back("neck") == pytest.approx(10 * U.rule["neck_share"])
    assert rotation_angle(B["head"][:3, :3]) < 1e-9
    last = np.eye(4)
    for b in ("spine_02", "spine_03", "neck", "head"):                          # no joint comes apart: both bones carry it to the same place
        p = np.append(rest[b][:3, 3], 1)
        assert np.linalg.norm((B[b] @ p - last @ p)[:3]) < 1e-12
        last = B[b]


def test_the_press_keeps_forearm_and_weight_and_spares_the_shoulder(parts, presses):
    """The load is balanced in the room, so forearm, handle and elbow bend are the same; the chest takes over a part of the arm's elevation."""
    sk = parts[0]
    d, moving, still = presses
    P, Q = poses_from_motion(sk, moving), poses_from_motion(sk, still)
    for f in (0, 6, 13):
        for s in "RL":
            a, b = moving["solver"][f][s], still["solver"][f][s]
            fore = lambda i: np.subtract(i["wjc"], i["ejc"]) / np.linalg.norm(np.subtract(i["wjc"], i["ejc"]))
            if f != 6:                                                           # between the key poses the timing differs by a hair: the heights are not quite the same
                assert np.abs(fore(a) - fore(b)).max() < 1e-9 and np.abs(np.subtract(a["handle_axis"], b["handle_axis"])).max() < 1e-6
            assert a["flexion"] == pytest.approx(b["flexion"], abs=0.6)
            H = P[f][sk.side_bone("hand", s)]
            assert np.linalg.norm(sk.landmark_world(P[f], f"WJC_{s}") - a["wjc"]) < 1e-6, "the report is in the room, like the pose"
            assert np.linalg.norm(H[:3, :3].T @ (np.array(a["handle"]) - H[:3, 3]) - np.linalg.inv(Q[f][sk.side_bone("hand", s)])[:3, :3] @ (np.array(b["handle"]) - Q[f][sk.side_bone("hand", s)][:3, 3])) < 1e-9
            for x, y in (("GH", "EJC"), ("EJCF", "WJCF")):                       # bones keep their length
                n = lambda p: np.linalg.norm(sk.landmark_world(p, f"{x}_{s}") - sk.landmark_world(p, f"{y}_{s}"))
                assert abs(n(P[f]) - n(sk.fk({}))) < 1e-9
    U = UpperBack(sk)
    for s in "RL":
        a, b = moving["solver"][13][s], still["solver"][13][s]
        assert a["elevation"] < b["elevation"] - 5, "seen from the chest the arm goes less far"
        u = np.subtract(a["ejc"], a["gh"])
        assert moving["solver"][13]["body"]["upper_back"] == pytest.approx(U.bend([np.degrees(np.arccos(-u[2] / np.linalg.norm(u)))] * 2), abs=0.3), "counted from the plumb line"
    assert moving["solver"][0]["body"]["upper_back"] < 0.1
    assert "body" not in still["solver"][13] and all(b not in still["frames"][13]["rot"] for b in ("spine_02", "spine_03", "neck", "head"))
    for b in ("pelvis", "spine_01"):
        assert rotation_angle(P[13][b][:3, :3] @ sk.fk({})[b][:3, :3].T) < 1e-9, "hips and lower back stay"


def level(sk, m, d, bal=None):
    cl, _ = bc.check_body(sk, m, d, bal)
    out = {}
    for r in cl.rows:
        if r["id"] not in out or ("ok", "warn", "fail").index(r["level"]) > ("ok", "warn", "fail").index(out[r["id"]]):
            out[r["id"]] = r["level"]
    return out


def test_the_check_accepts_the_rule_and_finds_a_rigid_chest_a_lean_and_a_hollow_back(parts, presses):
    from hgpt_engine.rotations import axis_angle, from_quat_wxyz, to_quat_wxyz
    sk = parts[0]
    d, moving, still = presses
    good = level(sk, moving, d, parts[3])
    assert {good[k] for k in ("trunk.upper_back", "trunk.lower_back", "technique.hips_still", "technique.no_lean_back", "technique.face_level", "balance.over_feet")} == {"ok"}
    assert level(sk, still, d)["trunk.upper_back"] == "fail"
    side = UpperBack(sk).axis

    def tipped(bone, deg):                                                       # one bone turned further back, more and more towards the top
        m = copy.deepcopy(moving)
        for f, q in enumerate(m["frames"]):
            R0 = sk.bones[bone].rest[:3, :3]
            q["rot"][bone] = to_quat_wxyz(from_quat_wxyz(q["rot"].get(bone, [1, 0, 0, 0])) @ (R0.T @ axis_angle(side, -deg * f / 13) @ R0))
        return level(sk, m, d)
    lean = tipped("spine_03", 25)
    assert lean["trunk.upper_back"] == "fail" and lean["technique.no_lean_back"] == "fail" and lean["technique.face_level"] == "fail"
    hollow = tipped("spine_01", 12)
    assert hollow["trunk.lower_back"] == "fail"
    assert tipped("pelvis", 10)["technique.hips_still"] == "fail"


@pytest.mark.parametrize("legs", ["fixed", "planted"])
def test_any_exercise_can_use_it(parts, legs):
    """A straight-armed raise to overhead: the chest follows, and the arm still points where the file says, seen from the room."""
    sk, ch, L, bal = parts
    d = {"schema": moves.SCHEMA, "id": "raise", "fps": 20, "frame_count": 10, "modules": {"arms": "room", "legs": legs, "upper_back": "with_arms"},
         "equipment": [{"id": "d", "type": "dumbbell", "hand": s, "mass_kg": 2} for s in "RL"],
         "keyposes": {"low": {"arms": {"both": {"elbow_flexion": 15, "elevation": 40, "plane": 30, "crease": 0, "palm": 0, "wrist_extension": 0}}},
                      "high": {"arms": {"both": {"elbow_flexion": 15, "elevation": 160, "plane": 30, "crease": 0, "palm": 0, "wrist_extension": 0}}}},
         "timeline": [{"name": "up", "from": 0, "to": 9, "start": "low", "end": "high", "easing": "minimum_jerk"}]}
    m = moves.generator(sk, d, ch, {}, L, bal).generate()
    P, rest = poses_from_motion(sk, m), sk.fk({})
    turn = lambda f, b: rotation_angle(P[f][b][:3, :3] @ rest[b][:3, :3].T)
    U = UpperBack(sk)
    assert turn(0, "spine_03") < 0.5 and turn(9, "spine_03") == pytest.approx(U.rule["chest_share"] * U.bend([160, 160]), abs=0.2)
    assert turn(9, "head") < 0.2 and turn(9, "pelvis") < 1e-6
    for s in "RL":
        u = sk.landmark_world(P[9], f"EJC_{s}") - sk.landmark_world(P[9], f"GH_{s}")
        assert np.degrees(np.arccos(-u[2] / np.linalg.norm(u))) == pytest.approx(160, abs=0.2)


def test_mistakes_are_named(parts):
    d = json.loads((EX / "standing_dumbbell_shoulder_press_v4.json").read_text())
    d["modules"]["upper_back"] = "sometimes"
    from hgpt_engine.press import validate_definition
    assert any("upper_back" in e for e in validate_definition(d))
    e = json.loads((EX / "dumbbell_lateral_raise_v1.json").read_text())
    e["modules"]["upper_back"] = "sometimes"
    assert any("upper_back" in x for x in moves.validate(e))
    with pytest.raises(ValueError):
        UpperBack(parts[0], {**UpperBack(parts[0]).rule, "onset_deg": [100, 90]})


def test_at_the_top_the_elbow_stands_over_the_shoulder(parts):
    """An elbow with a hinge set at a slant pushes the elbow forward; the arm is turned outwards just as far as that needs, and the forearm does not change."""
    sk, ch = parts[:2]
    d = load_definition(EX / "standing_dumbbell_shoulder_press_v5.json")
    plain = copy.deepcopy(d)
    plain["keyposes"]["lockout"].pop("upper_arm_forward_max")
    G, G0 = ExerciseGenerator2(sk, d, ch), ExerciseGenerator2(sk, plain, ch)
    s, flare = "R", G.fields.index("elbow_flare")
    q0 = G0._spec("lockout", s)

    def lean(q):
        Q, f = ch.press_turn(s, *q[:4])
        u = Q @ ch.side[s]["u"]
        return np.degrees(np.arctan2(u[0], u[1])), f
    before = lean(q0)[0]
    asked = before - 2.0
    q = G._in_line("test", s, q0, asked)
    after, f = lean(q)
    assert after == pytest.approx(asked, abs=1e-3) and q[flare] < q0[flare]
    assert np.allclose(f, lean(q0)[1], atol=1e-9) and np.allclose(np.delete(q, flare), np.delete(q0, flare)), "only the turn about the arm changes"
    assert np.allclose(G._in_line("fine", s, q0, before + 1), q0), "an arm that already stands well is left alone"
    with pytest.raises(ExerciseError):
        G._in_line("never", s, q0, before - 80)
