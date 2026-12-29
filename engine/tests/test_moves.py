"""Pelvis and spine over planted feet, general key poses, and arms worked out relative to a leaning trunk."""
import json
from pathlib import Path

import numpy as np
import pytest

import synthetic
from hgpt_engine import moves
from hgpt_engine.adapter import thorax_of
from hgpt_engine.arm import EVEN_TURN, ArmChain
from hgpt_engine.balance import Balance
from hgpt_engine.body import BodyChain
from hgpt_engine.deform import ModelPackage, RigEvaluator
from hgpt_engine.exercise import ExerciseError
from hgpt_engine.girdle import GirdleSolver
from hgpt_engine.ik import solve_pose
from hgpt_engine.layers import TissueResult
from hgpt_engine.legs import LegChain, add_leg_landmarks
from hgpt_engine.ownership import basis_from_frame
from hgpt_engine.rotations import axis_angle
from hgpt_engine.stage import Stage
from test_legs import leg_skin

HERE = Path(__file__).resolve().parent.parent / "exercises"
E3 = [p for p in sorted(HERE.glob("*.json")) if json.loads(p.read_text())["schema"] == moves.SCHEMA]
HANDLE = {"handle_centre_hand": [0.07, 0.0, -0.03], "handle_axis_hand": [0.0, 1.0, 0.0]}


@pytest.fixture(scope="module")
def parts():
    sk = synthetic.calibrated(half_bone=True)
    X, tris = leg_skin(sk)
    add_leg_landmarks(sk, X, tris)
    ch = ArmChain(sk, GirdleSolver(sk, thorax_of(sk)), twist_share=EVEN_TURN, grip={s: HANDLE for s in "RL"})
    return sk, ch, LegChain(sk), Balance(sk, "male", X)


def body_of(parts):
    return BodyChain(parts[0], parts[2], parts[3])


def bare(sk):
    return lambda world, heads, D: solve_pose(sk, world, heads)[1]


# ---------------------------------------------------------------------------------------------- pelvis, spine, feet
@pytest.mark.parametrize("q", [{}, {"knee_flexion": 20, "trunk_lean": 60}, {"knee_flexion": 100, "trunk_lean": 35, "weight_forward": 0.05}, {"knee_flexion": 60, "trunk_lean": 40, "lumbar_flexion": 25, "neck_extension": 20}])
def test_the_body_stands_as_asked_and_does_not_fall(parts, q):
    sk, _, _, bal = parts
    B = body_of(parts)
    world, heads, D, rep = B.solve(q, bare(sk))
    P = solve_pose(sk, world, heads)[1]
    fw, up = np.asarray(sk.forward, float), np.asarray(sk.up, float)
    want = {**B.standing, **q}
    assert rep["knee_flexion"] == pytest.approx(want["knee_flexion"], abs=1e-3)
    heel, toes = bal.support()
    assert (bal.centre(P) - bal.centre(sk.fk({}))) @ fw == pytest.approx(want["weight_forward"] * (toes - heel), abs=1e-6)
    for s in "RL":                                               # both feet exactly where they stood
        for b in ("foot", "toe"):
            assert np.abs(P[sk.side_bone(b, s)] - sk.bones[sk.side_bone(b, s)].rest).max() < 1e-6
    # measured on the pose itself: how far the chest is tipped, how much of it the spine did
    turn = lambda b: P[b][:3, :3] @ sk.bones[b].rest[:3, :3].T
    tip = lambda b: np.degrees(np.arctan2((turn(b) @ up) @ fw, (turn(b) @ up) @ up))
    assert tip("spine_03") == pytest.approx(want["trunk_lean"], abs=1e-6)
    assert tip("spine_03") - tip("pelvis") == pytest.approx(want["lumbar_flexion"], abs=1e-6)
    assert tip("spine_03") - tip("head") == pytest.approx(want["neck_extension"], abs=1e-6)
    for a, b in (("pelvis", "spine_01"), ("spine_01", "spine_02"), ("spine_02", "spine_03"), ("spine_03", "neck"), ("neck", "head")):
        at_rest = np.linalg.inv(sk.bones[a].rest) @ sk.bones[b].rest       # joints of the spine stay together
        assert np.abs((P[a] @ at_rest)[:3, 3] - P[b][:3, 3]).max() < 1e-9


def test_a_weight_in_front_moves_the_hips_back(parts):
    B = body_of(parts)
    q = {"knee_flexion": 20, "trunk_lean": 45}
    empty = B.solve(q, bare(parts[0]))[3]
    held = B.solve(q, bare(parts[0]), [(0.3, lambda D: B.hip + np.asarray(parts[0].forward) * 0.5)])[3]
    assert held["hips_forward_mm"] < empty["hips_forward_mm"] - 20


def test_an_impossible_stand_is_refused_not_faked(parts):
    with pytest.raises(ValueError, match="no stand found"):
        body_of(parts).solve({"knee_flexion": 0, "trunk_lean": 0, "weight_forward": 3.0}, bare(parts[0]))


# ---------------------------------------------------------------------------------------------- whole exercises
def flat_back(sk):
    """A made-up back: a level board from the hips to above the shoulders, 9 cm behind the hips, and the back of a head."""
    hip = sum(np.asarray(sk.bones[sk.side_bone("thigh", s)].rest[:3, 3]) for s in "RL") / 2
    up, fw = np.asarray(sk.up, float), np.asarray(sk.forward, float)
    across = np.cross(up, fw)
    board = [hip - 0.09 * fw + z * up + x * across for z in np.linspace(-0.05, 0.5, 23) for x in (-0.1, 0, 0.1)]
    return {"trunk": np.array(board), "head": np.array([hip - 0.05 * fw + 0.7 * up])}


class ReadyHold:
    """Stands for a solved two-handed hold (the solver itself: test_supports)."""
    def __init__(self, sk, ch):
        self.sk, self.grip, self.record = sk, {s: {} for s in "RL"}, {}

    def solve(self):
        return {s: {"elbow_flexion": 125.0, "elevation": 15.0, "plane": 55.0, "crease": -20.0, "palm": -40.0, "wrist_extension": 40.0} for s in "RL"}

    def track(self, poses):
        o = np.r_[np.asarray(self.sk.bones["spine_03"].rest[:3, 3]) + 0.3 * np.asarray(self.sk.forward), 1]
        inv = np.linalg.inv(self.sk.bones["spine_03"].rest)
        return [{"centre": (P["spine_03"] @ inv @ o)[:3].tolist(), "axis": [0, 0, 1.0], "rotation": [1.0, 0, 0, 0]} for P in poses]


@pytest.fixture(scope="module", params=[p.stem for p in E3])
def played(request, parts):
    sk, ch, legs, bal = parts
    d = json.loads((HERE / f"{request.param}.json").read_text())
    G = moves.generator(sk, d, ch, legs=legs, balance=bal, back=flat_back(sk) if d.get("support") else None, hold=ReadyHold(sk, ch) if d.get("hold") else None)
    motion = G.generate()
    return d, G, motion, [sk.fk(basis_from_frame(f)) for f in motion["frames"]]


def test_there_are_exercises_of_the_new_kind():
    assert {p.stem for p in E3} >= {"standing_dumbbell_biceps_curl_v1", "dumbbell_lateral_raise_v1", "bodyweight_squat_v1", "dumbbell_romanian_deadlift_v1",
                                      "bent_over_dumbbell_row_v1", "dumbbell_bench_press_v1", "goblet_squat_v1"}


def test_every_key_pose_is_reached_and_the_loop_closes(played, parts):
    d, G, motion, poses = played
    ch = parts[1]
    for ph in d["timeline"]:
        for name, f in ((ph["start"], ph["from"]), (ph["end"], ph["to"])):
            for s in "RL":
                a = ch.elbow_angles(s, poses[f])
                want = G.keys[name]["arms"][s]["elbow_flexion"]
                assert motion["solver"][f][s]["flexion"] == pytest.approx(want, abs=1e-9)
                assert a["flexion"] == pytest.approx(want, abs=max(0.5, 0.01 * want))      # measured on the bones, about the axis of the ISB frame, which is not quite the hinge's: the gap grows with the bend
                assert a["elbow_gap_mm"] < 1e-3 and a["wrist_gap_mm"] < 1e-3
    assert max(np.abs(poses[-1][n] - poses[0][n]).max() for n in poses[0]) < 1e-9


def test_nothing_jumps(played):
    """The largest change of speed between two frames, against the length of the path of one lift. An even start and stop needs 5.8 / frames squared of it; a jump
    of a hundredth of the path would show. Half a millimetre is let pass: the shoulder blade travels 6 mm in all."""
    d, _, motion, poses = played
    H = np.array([[p[n][:3, 3] for n in p] for p in poses])
    a = np.linalg.norm(H[2:] - 2 * H[1:-1] + H[:-2], axis=2).max(0)
    lift = next(p for p in d["timeline"] if p["start"] != p["end"])
    n = lift["to"] - lift["from"]
    path = np.linalg.norm(np.diff(H[lift["from"]:lift["to"] + 1], axis=0), axis=2).sum(0)
    assert (a <= 2.2 * 5.8 / n ** 2 * path + 5e-4).all(), max((round(x / max(y, 1e-9) * n ** 2 / 5.8, 2), b) for x, y, b in zip(a, path, poses[0]))


def test_what_is_held_stays_in_the_hand_and_the_hand_empties_without_it(played, parts):
    d, _, motion, poses = played
    sk = parts[0]
    assert set(motion["equipment"]) == {e["hand"] for e in d["equipment"]}
    for s, e in [(h, e) for k, e in motion["equipment"].items() for h in ("RL" if k == "both" else k)]:
        q = [np.linalg.inv(P[sk.side_bone("hand", s)]) @ np.r_[f["centre"], 1] for P, f in zip(poses, e["frames"])]
        assert np.ptp(np.array(q), axis=0).max() < 1e-9


def test_planted_feet_stay_and_the_weight_stays_over_them(played, parts):
    d, _, motion, poses = played
    sk = parts[0]
    for P in poses:
        for s in "RL":
            assert np.abs(P[sk.side_bone("foot", s)] - sk.bones[sk.side_bone("foot", s)].rest).max() < 1e-6
    if d["modules"]["legs"] == "planted":
        if d.get("support"):                                     # lying, nothing has to balance; the back is level and the pad gives way a little
            assert all("weight_on_foot" not in i["body"] and i["body"]["knee_flexion"] == pytest.approx(88, abs=1e-3) for i in motion["solver"])
        else:
            assert all(0.3 < i["body"]["weight_on_foot"] < 0.65 for i in motion["solver"])
        assert all(np.linalg.norm(np.subtract(sk.landmark_world(P, f"KJC_{s}"), sk.landmark_world(P, f"KJCS_{s}"))) < 1e-9 for P in poses for s in "RL")


# ---------------------------------------------------------------------------------------------- the line from shoulder to hand
@pytest.mark.parametrize("lean", [0.0, 60.0])
def test_a_hanging_arm_is_plumb_in_the_room_whatever_the_trunk_does(parts, lean):
    sk, ch, legs, bal = parts
    arms = {"both": {"elbow_flexion": 10, "hand_elevation": 0, "hand_plane": 0, "crease": -20, "handle_yaw": -20, "wrist_extension": 5}}
    k = {"arms": arms, "body": {"knee_flexion": 20, "trunk_lean": lean}}
    d = {"schema": moves.SCHEMA, "id": "x", "fps": 20, "frame_count": 1, "modules": {"arms": "room", "legs": "planted", "timing": "hips"}, "keyposes": {"a": k},
         "timeline": [{"from": 0, "to": 0, "start": "a", "end": "a"}], "equipment": [{"hand": s, "mass_kg": 10} for s in "RL"]}
    m = moves.generator(sk, d, ch, legs=legs, balance=bal).generate()
    i = m["solver"][0]
    for s in "RL":
        v = np.asarray(i[s]["handle"]) - i[s]["gh"]
        assert np.degrees(np.arccos(-(v / np.linalg.norm(v)) @ sk.up)) < 1e-4
        assert abs(i[s]["handle_off_level"]) < 0.01


def test_mistakes_in_a_file_are_named():
    d = json.loads((HERE / "bodyweight_squat_v1.json").read_text())
    assert moves.validate(d) == []
    d["keyposes"]["bottom"]["body"]["trunk_len"] = 1
    d["keyposes"]["bottom"]["arms"]["both"].update(elevation=10, plane=0, elbow=3)
    d["modules"]["timing"] = "clock"
    text = "; ".join(moves.validate(d))
    assert "trunk_len" in text and "either elevation and plane or hand_elevation" in text and "unknown ['elbow']" in text and "timing" in text
    with pytest.raises(ExerciseError):
        moves.ExerciseGenerator3(None, d, None)


# ---------------------------------------------------------------------------------------------- shapes and flesh on a trunk that leans
def leaning_package(tmp_path):
    """The synthetic arm, but its trunk hangs on a pelvis, and its driven shape reads a height in the room as those of the female fixture do."""
    p = synthetic.write_package(tmp_path / "p")
    text = (p / "package.json").read_text().replace('"trunk"', '"spine_03"')
    m = json.loads(text)
    root = {**m["bones"][0], "name": "pelvis"}
    m["bones"][0]["parent"] = "pelvis"
    m["bones"].insert(0, root)
    up = {"name": "z", "type": "TRANSFORMS", "targets": [{"object": "R", "bone": "arm", "transform_type": "LOC_X", "transform_space": "WORLD_SPACE", "rotation_mode": "AUTO", "data_path": ""}]}
    for d in m["meshes"][0]["shape_keys"]["drivers"]:
        d["variables"], d["expression"] = d["variables"] + [up], "min(1.0, e / 1.0) + 10 * abs(z - 0.25)"
    (p / "package.json").write_text(json.dumps(m))
    return ModelPackage(p)


def test_a_leaning_trunk_does_not_switch_on_the_arms_shapes(tmp_path):
    pkg = leaning_package(tmp_path)
    ev = RigEvaluator(pkg)
    arm = {"arm": axis_angle((0, 0, 1), 50)}
    lean = {"pelvis": axis_angle((0, 0, 1), 35), "spine_03": axis_angle((0, 0, 1), 20)}
    A, B = ev.pose(arm), ev.pose({**arm, **lean})
    D = ev.trunk_motion(B)
    assert np.degrees(np.arccos((np.trace(D[:3, :3]) - 1) / 2)) == pytest.approx(55)
    for n in ("arm", "ref", "helper"):                           # the arm on the leaning trunk is the arm on the standing trunk, carried along
        assert np.allclose(B[n], D @ A[n], atol=1e-12)
    assert ev.key_values(pkg.body, A) == pytest.approx(ev.key_values(pkg.body, B))
    raw = ev._pose({**arm, **lean})[0]                           # as the model's file alone would do it: the shape reads the height in the room
    from hgpt_engine.deform import evaluate_driver
    assert evaluate_driver(pkg.body.key_drivers["bulge"], raw) > ev.key_values(pkg.body, A)["bulge"] + 0.05
    assert ev.trunk_motion(A) is None and ev.still(A) is A


def test_solved_flesh_rides_on_the_trunk_and_goes_over_into_the_loins(tmp_path):
    pkg = leaning_package(tmp_path)
    arm = {"arm": axis_angle((0, 0, 1), 50)}
    lean = {"pelvis": axis_angle((0, 0, 1), 35)}
    st = Stage(pkg)
    st.bases, st.n = [arm, {**arm, **lean}], 2
    X = st.positions(0)
    idx, w = np.where(X[:, 0] > 0.1)[0], None
    w = np.full(len(idx), 1.0)
    P = X[idx] + [0, 0, 0.01]                                    # "solved": pushed out by 10 mm, on the standing trunk
    r = {"idx": idx, "w": w, "P": np.array([P, P]), "frames": np.array([0, 1]), "rep_of_frame": np.array([0, 1])}
    st.tissue = TissueResult({})
    st.tissue.side = {"R": r}
    D = st.ev.trunk_motion(st.pose(1))
    assert np.allclose(st.positions(0)[idx], P, atol=1e-12)
    assert np.allclose(st.positions(1)[idx], P @ D[:3, :3].T + D[:3, 3], atol=1e-9)
    assert st.carried(pkg.body, 0) is None


def test_skin_between_a_raised_arm_and_the_chest_is_carried_like_its_neighbours(tmp_path):
    """Half on the arm and half on the chest: blended, two bones that point in opposite ways squash this skin flat, which must not spoil how it is carried."""
    pkg = leaning_package(tmp_path)
    st = Stage(pkg)
    st.bases, st.n = [{"arm": axis_angle((0, 0, 1), 179.9), "pelvis": axis_angle((0, 0, 1), 9)}], 1
    B = st.matrices(pkg.body, 0)[:, :, :3]
    assert np.abs(np.linalg.det(B)).min() < 0.05, "the example has such skin"
    D = st.ev.trunk_motion(st.pose(0))
    on = np.where(np.isin(pkg.body.w_bone, [pkg.bone_index["pelvis"]]), pkg.body.w, 0).sum(1) == 0
    M = st.carried(pkg.body, 0)[on]
    assert on.any() and np.allclose(M, D[:3], atol=1e-9)
