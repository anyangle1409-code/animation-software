"""Regression suite for hgpt_engine (stdlib unittest; also runs under pytest).

    cd engine && python3 -m unittest discover -s tests -v

Each REGRESSION test injects a failure the project has met before and checks
that the verifier catches it.
"""
import copy
import json
import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import synthetic  # noqa: E402
from hgpt_engine import rotations as R  # noqa: E402
from hgpt_engine.adapt import place_landmarks  # noqa: E402
from hgpt_engine.biomech import GirdleRules  # noqa: E402
from hgpt_engine.exercise import ExerciseGenerator, load_definition, poses_from_motion, validate_definition  # noqa: E402
from hgpt_engine.ik import ArmSolver, solve_pose  # noqa: E402
from hgpt_engine.isb import Frames  # noqa: E402
from hgpt_engine.muscles import _wrap_segment  # noqa: E402
from hgpt_engine.skeleton import Skeleton  # noqa: E402
from hgpt_engine.verify import STATUS_LEVELS, status_from_reports, verify_motion  # noqa: E402

PRESS = ROOT / "exercises" / "standing_dumbbell_shoulder_press.json"


def make_skel(right_suffix="_l"):
    sk = Skeleton.from_profile(synthetic.build(right_suffix))
    place_landmarks(sk, 1.82)
    return sk


_CACHE = {}


def press(right_suffix="_l"):
    if right_suffix not in _CACHE:
        sk = make_skel(right_suffix)
        d = load_definition(PRESS)
        m = ExerciseGenerator(sk, d).generate()
        _CACHE[right_suffix] = (sk, d, m, verify_motion(sk, m, d))
    return _CACHE[right_suffix]


def row(rep, check, side=None):
    for r in rep["rows"]:
        if r["check"] == check and (side is None or r["side"] == side):
            return r
    raise KeyError(check)


class Rotations(unittest.TestCase):
    def test_euler_round_trips(self):
        rng = np.random.default_rng(1)
        for _ in range(50):
            a, b, c = rng.uniform(-80, 80, 3)
            self.assertTrue(np.allclose(R.euler_yxz(R.compose("yxz", [a, b, c])), (a, b, c), atol=1e-6))
            self.assertTrue(np.allclose(R.euler_zxy(R.compose("zxy", [a, b, c])), (a, b, c), atol=1e-6))
            bb = abs(b) + 5
            self.assertTrue(np.allclose(R.compose("yxy", R.euler_yxy(R.compose("yxy", [a, bb, c]))),
                                        R.compose("yxy", [a, bb, c]), atol=1e-9))

    def test_quaternion_round_trip(self):
        rng = np.random.default_rng(2)
        for _ in range(50):
            M = R.axis_angle(rng.normal(size=3), rng.uniform(-179, 179))
            self.assertTrue(np.allclose(R.from_quat_wxyz(R.to_quat_wxyz(M)), M, atol=1e-9))


class SkeletonLayer(unittest.TestCase):
    def test_identity_basis_is_rest(self):
        sk = make_skel()
        P = sk.fk({})
        for n in sk.order:
            self.assertTrue(np.allclose(P[n], sk.bones[n].rest))

    def test_world_rotation_round_trip(self):
        sk = make_skel()
        target = R.axis_angle([0.3, 0.2, 0.9], 40) @ sk.bones["upperarm_l"].rest[:3, :3]
        _, pose = solve_pose(sk, {"upperarm_l": target}, {})
        self.assertTrue(np.allclose(pose["upperarm_l"][:3, :3], target, atol=1e-9))

    def test_REGRESSION_side_label_audit(self):
        """Historic chirality failures: a profile that names the sides wrongly must be caught."""
        good = make_skel("_l")
        self.assertTrue(good.check_side_labels()["consistent"])
        prof = synthetic.build("_l")
        prof["conventions"]["right_suffix"], prof["conventions"]["left_suffix"] = "_r", "_l"
        bad = Skeleton.from_profile(prof)
        self.assertFalse(bad.check_side_labels()["consistent"])

    def test_both_side_conventions_give_the_same_motion(self):
        _, _, _, rep_l = press("_l")
        _, _, _, rep_r = press("_r")
        for key in ("HT", "EL"):
            a = np.array([f[key]["elevation" if key == "HT" else "flexion"] for f in rep_l["angles"]["R"]])
            b = np.array([f[key]["elevation" if key == "HT" else "flexion"] for f in rep_r["angles"]["R"]])
            self.assertLess(np.abs(a - b).max(), 1e-6)


class ISBSigns(unittest.TestCase):
    def setUp(self):
        self.sk = make_skel()
        self.rest = self.sk.fk({})

    def _scap_delta(self, Q):
        sk = self.sk
        world = {"scapula_l": Q @ sk.bones["scapula_l"].rest[:3, :3]}
        _, pose = solve_pose(sk, world, {})
        a0 = Frames(sk, self.rest, "R").scapulothoracic()
        a1 = Frames(sk, pose, "R").scapulothoracic()
        return {k: a1[k] - a0[k] for k in a0}

    def test_upward_rotation_sign(self):
        # anatomical right is -X; anterior is -Y. Upward rotation of the right scapula moves the
        # inferior angle laterally (-X): a rotation about the posterior-anterior axis.
        d = self._scap_delta(R.axis_angle([0, 1, 0], 15))
        self.assertGreater(d["upward_rotation"], 10)

    def test_elbow_flexion_value(self):
        sk = self.sk
        solver = ArmSolver(sk)
        gh = self.rest["upperarm_l"][:3, 3]
        side = solver.side["R"]
        # forearm pointing forward with the upper arm hanging: 90 deg flexion
        el = gh + np.array([0, 0, -side["Lu"]])
        target_dir = np.array([0, -1.0, 0])
        u_rest = self.rest["forearm_l"][:3, 3] - gh
        Qh = R.rotation_between(u_rest, el - gh)
        f_rest = self.rest["hand_l"][:3, 3] - self.rest["forearm_l"][:3, 3]
        Qf = R.rotation_between(Qh @ f_rest, target_dir) @ Qh
        world = {"upperarm_l": Qh @ sk.bones["upperarm_l"].rest[:3, :3],
                 "forearm_l": Qf @ sk.bones["forearm_l"].rest[:3, :3]}
        _, pose = solve_pose(sk, world, {})
        self.assertAlmostEqual(Frames(sk, pose, "R").elbow()["flexion"], 90.0, delta=0.5)


class GirdleAndIK(unittest.TestCase):
    def test_rules_are_rest_relative(self):
        sk = make_skel()
        sv = ArmSolver(sk, scapulothoracic_contact=False)
        Qc, Qs, g = sv.girdle_rotations("R", sv.side["R"]["elev_rest"])
        self.assertTrue(np.allclose(Qc, np.eye(3), atol=1e-9) and np.allclose(Qs, np.eye(3), atol=1e-9))

    def test_rules_monotone_upward_rotation(self):
        r = GirdleRules()
        vals = [r.at(e)["ST_upward_rotation"] for e in range(0, 171, 10)]
        self.assertTrue(all(b >= a for a, b in zip(vals, vals[1:])))
        self.assertLessEqual(r.gh_share(170), 125)

    def test_ik_reaches_targets_and_keeps_ac(self):
        sk = make_skel()
        sv = ArmSolver(sk)
        rng = np.random.default_rng(3)
        gh = sk.fk({})["upperarm_l"][:3, 3]
        for _ in range(12):
            target = gh + np.array([-0.15, -0.1, 0.25]) + rng.uniform(-0.08, 0.08, 3)
            w, h, info = sv.solve_side("R", target, sk.up)
            world = dict(w)
            world.update(sv.finger_world("R", w["hand_l"], None))
            _, pose = solve_pose(sk, world, h)
            self.assertEqual(info["reach"], "ok")
            hand = pose["hand_l"]
            Q = hand[:3, :3] @ sv.rest_pose["hand_l"][:3, :3].T
            c = hand[:3, 3] + Q @ (sv.side["R"]["M"].T @ sv.side["R"]["grip_off_rest"])
            self.assertLess(np.linalg.norm(c - target), 5e-4)
            gap = np.linalg.norm(sk.landmark_world(pose, "AC_R") - sk.landmark_world(pose, "ACC_R"))
            self.assertLess(gap, 1e-6)

    def test_unreachable_is_reported(self):
        sk = make_skel()
        sv = ArmSolver(sk)
        gh = sk.fk({})["upperarm_l"][:3, 3]
        _, _, info = sv.solve_side("R", gh + np.array([0, 0, 1.5]), sk.up)
        self.assertEqual(info["reach"], "clamped_far")

    def test_wrap_segment(self):
        c = np.zeros(3)
        L, _ = _wrap_segment(np.array([-1.0, 0.05, 0]), np.array([1.0, 0.05, 0]), c, 0.2)
        self.assertGreater(L, 2.0)
        L2, _ = _wrap_segment(np.array([-1.0, 0.5, 0]), np.array([1.0, 0.5, 0]), c, 0.2)
        self.assertAlmostEqual(L2, 2.0, places=9)


class ExerciseSchema(unittest.TestCase):
    def test_press_definition_valid(self):
        d = json.loads(PRESS.read_text())
        self.assertEqual(validate_definition(d), [])
        self.assertEqual((d["fps"], d["frame_count"], d["repetitions"]), (20, 160, 2))

    def test_broken_timeline_rejected(self):
        d = json.loads(PRESS.read_text())
        d["timeline"][3]["from"] = 51
        self.assertTrue(any("timeline[3]" in e for e in validate_definition(d)))
        d = json.loads(PRESS.read_text())
        d["timeline"][1]["end"] = "nope"
        self.assertTrue(validate_definition(d))


class PressVerification(unittest.TestCase):
    def test_core_checks_pass_on_synthetic(self):
        sk, d, m, rep = press()
        self.assertEqual(len(m["frames"]), 160)
        for check, side in (("equipment.grip_error_mm", "R"), ("equipment.grip_error_mm", "L"),
                            ("skeleton.joint_offset_drift_mm", None), ("temporal.loop_closure_deg", None),
                            ("temporal.foot_slide_mm", "R"), ("ik.reach", None),
                            ("skeleton.acromioclavicular_gap_mm", "R"), ("temporal.repetition_consistency_deg", None)):
            self.assertEqual(row(rep, check, side)["level"], "ok", check)
        self.assertLess(row(rep, "symmetry.HT.elevation_R_minus_L_deg")["value"], 0.5)

    def test_key_poses_reproduced(self):
        sk, d, m, rep = press()
        a = rep["angles"]["R"]
        self.assertAlmostEqual(a[0]["HT"]["elevation"], 78, delta=1.0)
        self.assertAlmostEqual(a[45]["HT"]["elevation"], 160, delta=1.0)
        self.assertAlmostEqual(a[45]["EL"]["flexion"], 10, delta=1.5)

    def test_REGRESSION_frame_spike_detected(self):
        sk, d, m, _ = press()
        m2 = copy.deepcopy(m)
        q = R.to_quat_wxyz(R.axis_angle([1, 0, 0], 35) @ R.from_quat_wxyz(m2["frames"][70]["rot"]["forearm_l"]))
        m2["frames"][70]["rot"]["forearm_l"] = q
        rep = verify_motion(sk, m2, d, with_muscles=False)
        self.assertEqual(row(rep, "temporal.acceleration_spike_ratio")["level"], "fail")

    def test_REGRESSION_elbow_hyperextension_detected(self):
        sk, d, m, _ = press()
        m2 = copy.deepcopy(m)
        poses = poses_from_motion(sk, m)
        rest = lambda n: sk.bones[n].rest[:3, :3]
        for f in list(range(40, 50)) + list(range(120, 130)):
            P = poses[f]
            u = P["forearm_l"][:3, 3] - P["upperarm_l"][:3, 3]
            v = P["hand_l"][:3, 3] - P["forearm_l"][:3, 3]
            Q = R.axis_angle(np.cross(u, v), -25)          # straighten past full extension
            world = Q @ P["forearm_l"][:3, :3]
            basis = rest("forearm_l").T @ rest("upperarm_l") @ P["upperarm_l"][:3, :3].T @ world
            m2["frames"][f]["rot"]["forearm_l"] = R.to_quat_wxyz(basis)
        rep = verify_motion(sk, m2, d, with_muscles=False)
        bad = [r for r in rep["rows"] if r["check"] in ("limits.EL.flexion", "exercise.elbow_min_flexion_deg")
               and r["side"] == "R" and r["level"] == "fail"]
        self.assertTrue(bad)

    def test_REGRESSION_stray_translation_detected(self):
        sk, d, m, _ = press()
        m2 = copy.deepcopy(m)
        m2["frames"][30].setdefault("loc", {})["forearm_l"] = [0.0, 0.01, 0.0]
        rep = verify_motion(sk, m2, d, with_muscles=False)
        self.assertEqual(row(rep, "skeleton.joint_offset_drift_mm")["level"], "fail")

    def test_REGRESSION_dumbbell_detached_detected(self):
        sk, d, m, _ = press()
        m2 = copy.deepcopy(m)
        m2["equipment"]["R"]["frames"][60]["centre"][2] += 0.05
        rep = verify_motion(sk, m2, d, with_muscles=False)
        self.assertEqual(row(rep, "equipment.grip_error_mm", "R")["level"], "fail")

    def test_REGRESSION_dumbbell_into_head_detected(self):
        sk, d, m, _ = press()
        m2 = copy.deepcopy(m)
        m2["equipment"]["R"]["frames"][45]["centre"] = sk.meta["head_sphere"]["centre"]
        rep = verify_motion(sk, m2, d, with_muscles=False)
        self.assertEqual(row(rep, "equipment.head_clearance_m", "R")["level"], "fail")

    def test_muscle_trends(self):
        sk, d, m, rep = press()
        tr = rep["muscles"]["trends"]
        self.assertTrue(tr)
        ok = {t["muscle"]: t["ok"] for t in tr if t["phase"] == "press_1"}
        for n in ("deltoid_middle_R", "latissimus_dorsi_R", "brachialis_R"):
            self.assertTrue(ok[n], n)

    def test_status_never_approved(self):
        sk, d, m, rep = press()
        clean = {"summary": {"ok": 1, "warn": 0, "fail": 0}, "rows": [{"check": "muscles.expected_trends", "level": "ok"}]}
        st = status_from_reports(clean, {"summary": {"fail": 0}}, {"summary": {"fail": 0}})
        self.assertEqual(st["status"], "REVIEW_CANDIDATE")
        self.assertNotEqual(st["status"], "APPROVED")
        self.assertEqual(STATUS_LEVELS[-1], "APPROVED")


if __name__ == "__main__":
    unittest.main()
