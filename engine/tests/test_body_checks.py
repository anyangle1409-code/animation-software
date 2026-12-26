"""Checks of hips, knees, spine, feet and balance: right on a correct squat, and each mistake put in by hand is found by the row meant for it."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from hgpt_engine import body_checks as bc
from hgpt_engine import moves
from hgpt_engine.arm import EVEN_TURN, ArmChain
from hgpt_engine.balance import Balance
from hgpt_engine.girdle import GirdleSolver
from hgpt_engine.legs import LegChain, add_leg_landmarks
from hgpt_engine.press import ExerciseError
from hgpt_engine.adapter import thorax_of
from hgpt_engine.rotations import axis_angle, from_quat_wxyz, to_quat_wxyz
from test_legs import leg_skin
from synthetic import calibrated

EX = Path(__file__).resolve().parent.parent / "exercises"


@pytest.fixture(scope="module")
def squat():
    sk = calibrated()
    X, T = leg_skin(sk)
    add_leg_landmarks(sk, X, T)
    d = json.loads((EX / "bodyweight_squat_v1.json").read_text())
    ch, legs, bal = ArmChain(sk, GirdleSolver(sk, thorax_of(sk)), twist_share=EVEN_TURN), LegChain(sk), Balance(sk, "male", X)
    d["frame_count"], d["timeline"] = 14, [{"name": "stand_1", "from": 0, "to": 1, "start": "stand", "end": "stand"}, {"name": "down_1", "from": 2, "to": 11, "start": "stand", "end": "bottom", "easing": "minimum_jerk"},
                                           {"name": "bottom_1", "from": 12, "to": 13, "start": "bottom", "end": "bottom"}]
    return sk, d, moves.generator(sk, d, ch, {}, legs, bal).generate(), bal


def rows(sk, motion, d, bal):
    cl, series = bc.check_body(sk, motion, d, bal)
    out = {}
    for r in cl.rows:
        k = r["id"]
        if k not in out or ("ok", "warn", "fail").index(r["level"]) > ("ok", "warn", "fail").index(out[k]["level"]):
            out[k] = r
    return out, series


def turned(motion, bone, axis, deg, frames):
    """The motion with one bone turned further about an axis of its own in some frames."""
    m = copy.deepcopy(motion)
    for f in frames:
        q = m["frames"][f]["rot"].get(bone, [1, 0, 0, 0])
        m["frames"][f]["rot"][bone] = to_quat_wxyz(from_quat_wxyz(q) @ axis_angle(axis, deg))
    return m


def test_a_correct_squat_passes_and_says_what_it_measured(squat):
    sk, d, motion, bal = squat
    got, series = rows(sk, motion, d, bal)
    bad = {k: (r["level"], r["value"]) for k, r in got.items() if r["level"] == "fail"}
    assert not bad
    want = d["keyposes"]["bottom"]["body"]
    b = series["body.body"][13]
    assert b["trunk_lean"] == pytest.approx(want["trunk_lean"], abs=0.05) and b["neck_extension"] == pytest.approx(want["neck_extension"], abs=0.05) and abs(b["spine_flexion"]) < 0.05
    assert np.mean([series[f"body.{s}"][13]["knee_flexion"] for s in "RL"]) == pytest.approx(want["knee_flexion"], abs=0.1)
    leg = motion["solver"][13]["body"]["leg"]["R"]                                  # measured another way than the solver reports it
    assert series["body.R"][13]["hip_flexion"] == pytest.approx(leg["hip_flexion"], abs=4.0)
    assert {"joint.gap.HIP", "joint.gap.KNEE", "joint.gap.ANKLE", "limits.HIP.flexion", "limits.SPINE.flexion", "foot.planted", "balance.over_feet", "technique.depth"} <= set(got)
    assert all(r["coverage"]["complete"] for r in got.values())


@pytest.mark.parametrize("bone, axis, deg, row", [("foot", (1, 0, 0), 12, "foot.flat"), ("spine_02", (0, 0, 1), 9, None), ("shin", (0, 1, 0), 0, None)])
def test_a_tipped_foot_and_a_twisted_back_are_found(squat, bone, axis, deg, row):
    sk, d, motion, bal = squat
    if bone == "spine_02":                                       # about the plumb line: a twist; about forward: a side bend
        up = sk.bones["spine_02"].rest[:3, :3].T
        for v, name in ((np.array([0, 0, 1.0]), "trunk.twist"), (np.array([0, -1.0, 0]), "trunk.sideways")):
            got, _ = rows(sk, turned(motion, "spine_02", up @ v, deg, range(5, 9)), d, bal)
            assert got[name]["level"] == "fail" and 5 <= got[name]["frame"] <= 8
    elif row:
        got, _ = rows(sk, turned(motion, sk.side_bone(bone, "R"), axis, deg, [6]), d, bal)
        assert got[row]["level"] == "fail" and got[row]["frame"] == 6 and got[row]["side"] == "right"
    else:
        assert rows(sk, motion, d, bal)[0]["trunk.twist"]["level"] == "ok"


def test_a_knee_that_falls_inward_or_bends_sideways_is_found(squat):
    sk, d, motion, bal = squat
    thigh, shin = sk.side_bone("thigh", "R"), sk.side_bone("shin", "R")
    own = lambda b: sk.bones[b].rest[:3, :3].T @ np.asarray(sk.forward, float)      # the forward axis as the bone sees it
    assert rows(sk, motion, d, bal)[0]["knee.inward"]["level"] == "ok"
    gave = [rows(sk, turned(turned(motion, thigh, own(thigh), a, [0]), shin, own(shin), -2 * a, [0]), d, bal)[0]["knee.inward"] for a in (8, -8)]
    assert sorted(r["level"] for r in gave) == ["fail", "ok"]                       # thigh one way, shin back the other: inside is a fault, outside is not
    bad = next(r for r in gave if r["level"] == "fail")
    assert bad["frame"] == 0 and bad["side"] == "right" and 40 < bad["value"] < 80
    side = sk.bones[shin].rest[:3, :3].T @ np.array([0, -1.0, 0])
    assert rows(sk, turned(motion, shin, side, 8, [9]), d, bal)[0]["knee.sideways"]["level"] == "fail"


def test_a_pose_that_falls_over_is_found_and_a_weight_in_front_counts(squat):
    sk, d, motion, bal = squat
    m = copy.deepcopy(motion)
    q = m["frames"][12]["loc"]
    q["pelvis"] = (np.asarray(q.get("pelvis", [0, 0, 0]), float) + sk.bones["pelvis"].rest[:3, :3].T @ np.asarray(sk.forward, float) * 0.3).tolist()
    got, _ = rows(sk, m, d, bal)
    assert got["balance.over_feet"]["level"] == "fail" and got["balance.over_feet"]["frame"] == 12 and got["foot.planted"]["level"] == "fail"
    P = [sk.fk({})]
    held = {"equipment": {"R": {"definition": {"mass_kg": 20}, "frames": [{"centre": (np.asarray(sk.forward) * 0.5 + np.asarray(sk.up)).tolist(), "axis": [1.0, 0, 0]}]}}}
    a, b = (bc.measures(sk, P, m, [0], bal)["body"][0]["weight_on_foot"] for m in (None, held))
    c0 = bal.centre(P[0])
    moved = 20 / 75 / (1 + 20 / 75) * (0.5 - c0 @ sk.forward)    # lever rule
    lo, hi = bal.support()
    assert b - a == pytest.approx(moved / (hi - lo), rel=1e-6)


def test_technique_rows_come_from_the_exercise_file(squat):
    sk, d, motion, bal = squat
    e = copy.deepcopy(d)
    e["checks"]["technique"] = [{"id": "too_low", "title": "t", "measure": "knee_flexion", "warn": 60, "fail": 90, "problem": "p"},
                                {"id": "still", "title": "t", "measure": "trunk_lean", "from_start": True, "phases": ["stand"], "warn": 1, "fail": 2, "problem": "p"},
                                {"id": "deep", "title": "t", "measure": "knee_flexion", "of": "smallest", "phases": ["bottom"], "warn": 100, "fail": 80, "problem": "p"}]
    got, _ = rows(sk, motion, e, bal)
    assert [got[f"technique.{k}"]["level"] for k in ("too_low", "still", "deep")] == ["fail", "ok", "ok"]
    for wrong, text in (({"measure": "nonsense"}, "unknown measure"), ({"phases": ["never"]}, "no phase")):
        e["checks"]["technique"][0].update(wrong)
        with pytest.raises(ValueError, match=text):
            bc.check_body(sk, motion, e, bal)
        e["checks"]["technique"][0].update({"measure": "knee_flexion", "phases": []})


def test_every_exercise_file_loads_and_its_technique_rows_are_complete():
    for f in sorted(EX.glob("*.json")):
        if json.loads(f.read_text())["schema"] != "hgpt.exercise/1":
            d = moves.load_definition(f)
            for r in d.get("checks", {}).get("technique", []):
                assert {"id", "title", "measure", "warn", "fail", "problem"} <= set(r)
    with pytest.raises((ExerciseError, KeyError)):
        moves.load_definition(EX.parent / "data" / "evidence_v1.json")


def test_limits_of_the_third_edition_keep_the_older_entries():
    a, b = (json.loads((EX.parent / "data" / f"joint_limits_v{k}.json").read_text())["limits"] for k in (2, 3))
    assert all(b[k] == v for k, v in a.items()) and {"HIP.flexion", "KNEE.flexion", "ANKLE.dorsiflexion", "SPINE.flexion"} <= set(b)
