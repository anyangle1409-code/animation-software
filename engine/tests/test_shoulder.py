"""Shoulder girdle, elbow, press v2, ownership and reference checks: known-good and known-bad cases (synthetic body)."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import reference as rf  # noqa: E402
from hgpt_engine import skeleton_checks as sc  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine.arm import ArmChain  # noqa: E402
from hgpt_engine.girdle import CONTACT, PARAMS, GirdleSolver  # noqa: E402
from hgpt_engine.ik import solve_pose  # noqa: E402
from hgpt_engine.press import ExerciseGenerator2, load_definition  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def model():
    sk = synthetic.calibrated()
    g = GirdleSolver(sk, thorax_of(sk))
    return sk, g, ArmChain(sk, g)


@pytest.fixture(scope="module")
def press(model):
    sk, g, c = model
    d = load_definition(ROOT / "exercises" / "standing_dumbbell_shoulder_press_v2.json")
    return d, ExerciseGenerator2(sk, d, c).generate()


def rows(checks, prefix):
    return [r for r in checks.rows if r["id"].startswith(prefix)]


# ------------------------------------------------------------------ girdle
def test_girdle_is_exactly_zero_at_rest_and_smooth(model):
    _, g, _ = model
    for s in "RL":
        e0 = g.side[s]["elev_rest"]
        assert np.abs(g.params(s, e0)).max() < 1e-9             # no change to the approved standing pose
        X = np.array([g.params(s, e) for e in np.arange(e0, 176, 1.0)])
        assert np.abs(np.diff(X, 2, axis=0)).max() < 0.12       # degrees per degree squared: no kinks


def test_acromioclavicular_joint_stays_closed(model):
    sk, g, c = model
    for s in "RL":
        for fl in (100, 60, 12):
            w, h, _ = c.pose(s, flexion=fl, flare=20)
            _, P = solve_pose(sk, w, h)
            for a, b in (("AC", "ACC"), ("GH", "GHS"), ("EJC", "EJCF"), ("WJC", "WJCF")):
                assert np.linalg.norm(sk.landmark_world(P, f"{a}_{s}") - sk.landmark_world(P, f"{b}_{s}")) < 1e-6


def test_contact_keeps_the_whole_costal_surface_on_the_ribs(model):
    sk, g, _ = model
    free = GirdleSolver(sk, thorax_of(sk), options={"contact": False})       # known bad: nothing holds the blade
    e = 160
    change = lambda q, s: np.abs(np.array(list(next(r for r in q.report(s, 20) if r["elevation"] == e)["gap_change_mm"].values())))
    for s in "RL":
        q, _ = g.solve(s), free.solve(s)
        good, bad = change(g, s), change(free, s)
        assert good[:4].max() < 6                               # medial border and tip
        assert bad.max() > 2 * good.max()


def test_both_sides_are_mirror_images(model):
    _, g, _ = model
    for e in (60, 110, 160):
        assert np.allclose(g.params("R", e), g.params("L", e), atol=1e-6)


# ------------------------------------------------------------------- elbow
def test_elbow_is_a_hinge_and_carrying_angle_falls_with_flexion(model):
    sk, _, c = model
    got = []
    for fl in (10, 40, 70, 100, 130):
        w, h, _ = c.pose("R", flexion=fl, flare=20)
        _, P = solve_pose(sk, w, h)
        got.append(c.elbow_angles("R", P))
    assert np.ptp([q["hinge_dot"] for q in got]) < 1e-6          # constant angle to the hinge = no sideways bending
    carry = [q["carrying"] for q in got]
    assert 9 < carry[0] < 13 and carry[-1] < 3                   # about 12 deg nearly straight, about zero when bent
    assert all(b < a for a, b in zip(carry, carry[1:]))
    assert [round(q["flexion"]) for q in got] == pytest.approx([10, 40, 70, 100, 130], abs=2)


def test_sideways_elbow_is_detected(model, press):
    sk, g, c = model
    d, m = press
    bad = copy.deepcopy(m)
    from hgpt_engine.rotations import from_quat_wxyz, to_quat_wxyz
    b = sk.side_bone("forearm", "R")
    M = sk.fk({})[b]
    ax = M[:3, :3].T @ np.cross(sk.landmark_world(sk.fk({}), "EL_R") - sk.landmark_world(sk.fk({}), "EM_R"),
                                 sk.landmark_world(sk.fk({}), "WJC_R") - sk.landmark_world(sk.fk({}), "EJC_R"))
    q = from_quat_wxyz(bad["frames"][27]["rot"][b])              # one frame that step-4 sampling skips
    bad["frames"][27]["rot"][b] = to_quat_wxyz(q @ axis_angle(ax / np.linalg.norm(ax), 9.0))
    full, _ = sc.check_skeleton(sk, bad, d, thorax_of(sk), mode="full")
    fast, _ = sc.check_skeleton(sk, bad, d, thorax_of(sk), mode="fast", subframes=False)
    r = next(q for q in rows(full, "elbow.sideways") if q["side"] == "right" and q["id"] == "elbow.sideways")
    assert r["level"] == "fail" and r["frame"] == 27 and r["coverage"]["complete"]
    r = next(q for q in rows(fast, "elbow.sideways") if q["side"] == "right")
    assert r["level"] == "ok" and not r["coverage"]["complete"] and "SAMPLED" in r["coverage"]["label"]


def test_forearm_and_wrist_angles_are_the_ones_asked_for(model):
    sk, _, c = model
    for s in "RL":
        for want in (0.0, 25.0, -30.0):
            w, h, info = c.pose(s, flexion=90, flare=0, palm_yaw=want, wrist_extension=want, level_handle=False)
            _, P = solve_pose(sk, w, h)
            q = sc.elbow_series(sk, [P], s)[0][0]
            assert q["wrist_back"] == pytest.approx(want, abs=0.5) and abs(q["wrist_side"]) < 1.5
            assert q["rotation"] == pytest.approx(info["pronation"], abs=3.0)           # the wrist landmarks ride on the hand, so bending the wrist adds up to 3 degrees


def variant(press, **change):
    d = copy.deepcopy(press[0])
    for k in d["keyposes"].values():
        k["both"].update(change)
    return d


def test_a_forearm_turned_too_far_and_a_folded_wrist_are_reported(model, press):
    sk, g, c = model
    level = lambda m, d: {(r["id"], r["side"]): r["level"] for r in sc.check_skeleton(sk, m, d, thorax_of(sk))[0].rows}
    good = level(press[1], press[0])
    assert {good[(k, s)] for k in ("limits.FA.rotation", "limits.WR.back", "limits.WR.side") for s in ("right", "left")} == {"ok"}
    d = variant(press, palm_yaw=125.0)
    assert level(ExerciseGenerator2(sk, d, c).generate(), d)[("limits.FA.rotation", "right")] == "fail"
    d = variant(press, wrist_extension=75.0)
    assert level(ExerciseGenerator2(sk, d, c).generate(), d)[("limits.WR.back", "left")] == "fail"


def test_a_carrying_angle_that_is_off_points_to_the_elbow(model, press):
    sk, _, _ = model
    P = sk.fk({})
    axis = np.cross(sk.landmark_world(P, "WJC_R") - sk.landmark_world(P, "EJC_R"), sk.landmark_world(P, "EL_R") - sk.landmark_world(P, "EM_R"))
    bad = turned(sk, press[1], "forearm", "R", range(160), axis, 25.0)
    r = {q["side"]: q for q in rows(sc.check_skeleton(sk, bad, press[0], thorax_of(sk))[0], "reference.elbow")}
    assert r["right"]["level"] == "fail" and r["right"]["layer"] == "elbow solver" and r["left"]["level"] == "ok"


def test_first_edition_limits_are_unchanged_in_the_second():
    a, b = (json.loads((ROOT / "data" / f"joint_limits_v{k}.json").read_text())["limits"] for k in (1, 2))
    assert all(b[k] == v for k, v in a.items()) and set(b) - set(a) == {"FA.rotation", "WR.back", "WR.side"}


def turned(sk, m, bone, s, frames, axis, deg):
    from hgpt_engine.rotations import from_quat_wxyz, to_quat_wxyz
    bad, b = copy.deepcopy(m), sk.side_bone(bone, s)
    ax = sk.fk({})[b][:3, :3].T @ axis
    for f in frames:
        q = from_quat_wxyz(bad["frames"][f]["rot"][b])
        bad["frames"][f]["rot"][b] = to_quat_wxyz(q @ axis_angle(ax / np.linalg.norm(ax), deg))
    return bad


def test_a_fault_in_the_second_repetition_only_is_named(model, press):
    sk, _, _ = model
    d, m = press
    P = sk.fk({})
    L = lambda n: sk.landmark_world(P, n)
    bad = turned(sk, m, "forearm", "R", [110], np.cross(L("EL_R") - L("EM_R"), L("WJC_R") - L("EJC_R")), 9.0)
    r = next(q for q in rows(sc.check_skeleton(sk, bad, d, thorax_of(sk))[0], "elbow.each_repetition") if q["side"] == "right")
    assert r["level"] == "fail" and r["frame"] == 110 and "repetition 1: 0.00" in r["note"] and "repetition 2: 9" in r["note"]
    assert r["coverage"]["dims"]["repetitions"] == [2, 2] or tuple(r["coverage"]["dims"]["repetitions"]) == (2, 2)


def test_an_upper_arm_that_twists_with_a_jerk_is_reported(model, press):
    sk, _, _ = model
    d, m = press
    P = sk.fk({})
    bad = turned(sk, m, "upperarm", "L", [27], sk.landmark_world(P, "EJC_L") - sk.landmark_world(P, "GH_L"), 12.0)          # one frame that step-4 sampling skips
    lv = lambda x: {q["side"]: (q["level"], q["frame"]) for q in rows(sc.check_skeleton(sk, x, d, thorax_of(sk))[0], "elbow.plane_smooth")}
    assert lv(m)["left"][0] == lv(m)["right"][0] == "ok"
    q = lv(bad)
    assert q["left"][0] == "fail" and q["left"][1] == 27 and q["right"][0] == "ok"


# ------------------------------------------------------------------- press
def test_press_passes_its_skeletal_checks_on_all_frames(model, press):
    sk, _, _ = model
    d, m = press
    c, _ = sc.check_skeleton(sk, m, d, thorax_of(sk))
    assert [r["id"] for r in c.rows if r["level"] == "fail"] == []
    assert all(r["coverage"]["complete"] for r in c.rows)
    assert c.summary()["coverage"] == "COMPLETE"


def test_lowering_mirrors_lifting_and_repetitions_match(press):
    _, m = press
    q = [np.concatenate([np.array(f["rot"][k]) for k in sorted(f["rot"])]) for f in m["frames"]]
    for k in range(30):
        assert np.allclose(q[10 + k], q[79 - k], atol=1e-6)     # way down = way up, reversed
        assert np.allclose(q[10 + k], q[90 + k], atol=1e-9)     # second repetition


def test_invalid_scapular_contact_is_reported(model, press):
    sk, _, _ = model
    d, m = press
    bad = copy.deepcopy(m)
    b = sk.side_bone("scapula", "L")
    for f in bad["frames"]:                                      # the v0.2 fault: blade pushed inward
        t = np.array(f["loc"].get(b, [0, 0, 0]), float)
        R = sk.bones[b].rest[:3, :3]
        f["loc"][b] = (t + R.T @ np.array([0, -0.016, 0])).tolist()
    c, _ = sc.check_skeleton(sk, bad, d, thorax_of(sk))
    r = {(q["id"], q["side"]): q["level"] for q in c.rows}
    assert r[("scapula.into_ribs", "left")] == "fail" and r[("scapula.into_ribs", "right")] != "fail"
    assert r[("joint.gap.AC", "left")] == "fail"


def turned_blade(sk, motion, side, line, deg):
    """The movement with one shoulder blade turned by ``deg`` about the line through two of its own points (positive lifts the far edge off the back)."""
    from hgpt_engine.ownership import basis_from_frame
    from hgpt_engine.rotations import to_quat_wxyz
    bad, b = copy.deepcopy(motion), sk.side_bone("scapula", side)
    for f in bad["frames"]:
        basis = basis_from_frame(f)
        pose = sk.fk(basis)
        a, c, far = (sk.landmark_world(pose, f"{k}_{side}") for k in line)
        u = (c - a) / np.linalg.norm(c - a)
        R = axis_angle(u, deg)
        if (R @ (far - a) + a)[1] < far[1]:                       # the model faces -Y: backwards is +Y
            R = axis_angle(u, -deg)
        X = np.eye(4)
        X[:3, :3], X[:3, 3] = R, a - R @ a
        W, B = np.eye(4), np.eye(4)
        W[:3] = np.asarray(pose[b])[:3]
        q = np.asarray(basis.get(b, np.eye(4)))
        B[:q.shape[0], :q.shape[1]] = q
        B = B @ np.linalg.inv(W) @ X @ W
        f["rot"][b], f["loc"][b] = list(map(float, to_quat_wxyz(B[:3, :3]))), B[:3, 3].tolist()
    return bad


def test_a_winged_blade_is_told_from_an_outer_border_that_tips_up(model, press):
    sk, _, _ = model
    d, m = press
    level = lambda c, i, s: {(q["id"], q["side"]): q["level"] for q in c.rows}[(i, s)]
    good, _ = sc.check_skeleton(sk, m, d, thorax_of(sk))
    assert level(good, "scapula.winging", "left") == "ok"
    winged, _ = sc.check_skeleton(sk, turned_blade(sk, m, "L", ("SB", "LB2", "MB2"), 20.0), d, thorax_of(sk))        # the inner border comes off the back
    assert level(winged, "scapula.winging", "left") in ("warn", "fail") and level(winged, "scapula.winging", "right") == "ok"
    tipped, _ = sc.check_skeleton(sk, turned_blade(sk, m, "L", ("TS", "AI", "LB2"), 14.0), d, thorax_of(sk))         # the outer border does, the inner one stays
    assert level(tipped, "scapula.winging", "left") == "ok" and level(tipped, "scapula.off_ribs", "left") in ("warn", "fail")


# --------------------------------------------------------------- reference
def test_generator_and_validator_use_different_sources():
    ev = rf.load_evidence()
    prior = json.loads((ROOT / "data" / "girdle_prior_v2.json").read_text())
    rf.assert_disjoint(ev, prior)
    with pytest.raises(ValueError):
        rf.assert_disjoint(ev, {"sources": ["mcclure_2001_scapula"]})
    src = (ROOT / "hgpt_engine" / "reference.py").read_text()
    assert "girdle_rules_v1" not in src.split('"""')[2] and "girdle_prior" not in src.split('"""')[2]


def test_reference_check_rejects_a_frozen_and_an_exaggerated_shoulder_blade(model, press):
    sk, _, _ = model
    d, m = press
    from hgpt_engine.exercise import poses_from_motion
    ok = [r for r in rf.validate_girdle(sk, poses_from_motion(sk, m)) if r["check"] == "reference.ST_upward_rotation"]
    assert all(abs(r["deviation_in_bands"]) < 1.5 for r in ok)
    frozen = copy.deepcopy(m)
    for f in frozen["frames"]:
        for s in "RL":
            for b in ("clavicle", "scapula"):
                f["rot"].pop(sk.side_bone(b, s), None)
                f["loc"].pop(sk.side_bone(b, s), None)
    r = [q for q in rf.validate_girdle(sk, poses_from_motion(sk, frozen)) if q["check"] == "reference.ST_upward_rotation"]
    assert all(not q["inside"] for q in r)


def test_unknown_evidence_is_never_silently_accepted():
    ev = rf.load_evidence()
    for r in ev["records"]:
        for k in ("title", "authors", "year", "method", "population", "convention", "angle_type", "confidence", "role"):
            assert r.get(k), (r["id"], k)
    assert ev["status"].startswith("UNVERIFIED")
    assert ev["not_obtained"]


# --------------------------------------------------------------- ownership
class FakePkg:
    """Three-bone rig: thorax, shoulder blade and a glide helper that carries skin."""

    def __init__(self, sk):
        from hgpt_engine.skeleton import Bone
        t = sk.bones["spine_03"]
        self.bones = dict(sk.bones)
        self.sk = sk
        for s in "RL":
            b = sk.bones[sk.side_bone("scapula", s)]
            self.bones[f"glide_{s}"] = Bone(f"glide_{s}", "spine_03", b.rest.copy(), b.length, True)
        self.order = list(sk.order) + ["glide_R", "glide_L"]
        self.bone_index = {n: i for i, n in enumerate(self.order)}
        self.bone_rec = {n: {"constraints": [], "rotation_mode": "XYZ"} for n in self.order}
        self.meta = {"bone_drivers": []}

        class Body:
            role = "body"
            co = np.vstack([self.bones[f"glide_{s}"].rest[:3, 3] + d for s in "RL" for d in np.eye(3) * .05])
            w_bone = np.repeat([[self.bone_index["glide_R"]], [self.bone_index["glide_L"]]], 3, 0)
            w = np.ones((6, 1))
        self.body = Body()
        self.meshes = [self.body]


def test_shoulder_blade_motion_applied_twice_or_not_at_all_is_detected(model, press):
    from hgpt_engine import ownership as ow
    sk, _, c = model
    d, _ = press
    pkg = FakePkg(sk)
    cfg = {"ownership": {"engine_follower": {"bones": ["glide_R", "glide_L"],
                                             "follows": {f"glide_{s}": sk.side_bone("scapula", s) for s in "RL"}}}}
    from hgpt_engine.skeleton import Skeleton
    sk2 = copy.copy(sk)
    sk2.bones, sk2.order = pkg.bones, pkg.order
    m = ExerciseGenerator2(sk2, d, ArmChain(sk2, GirdleSolver(sk2, thorax_of(sk2))), ow.followers(cfg)).generate()
    B = [ow.basis_from_frame(f) for f in m["frames"][:46:5]]
    ev = ow.make_evaluator(pkg, cfg)
    good = ow.audit(pkg, cfg, B, ev)
    assert good["problems"] == [] and all(abs(r["rotation_ratio"] - 1) < 1e-6 and r["applied"] == 1 for r in good["followers"].values())
    twice = ow.audit(pkg, cfg, ow.doubled_bases(pkg, cfg, B), ev)
    assert len(twice["problems"]) == 2 and "twice" in twice["problems"][0]
    none = ow.audit(pkg, cfg, [{k: v for k, v in b.items() if not k.startswith("glide")} for b in B], ev)
    assert len(none["problems"]) == 2 and "missing" in none["problems"][0]


# ------------------------------------------------------------------ a weight in the hand
def test_a_load_in_the_hand_is_an_option_that_is_off(model):
    sk, g, _ = model
    heavy, none = GirdleSolver(sk, thorax_of(sk), load=1.0), GirdleSolver(sk, thorax_of(sk), load=0.0)
    k = {n: i for i, n in enumerate(PARAMS)}
    for s in "RL":
        e0 = g.side[s]["elev_rest"]
        for e in (e0, 60.0, 110.0, 160.0):
            assert np.array_equal(none.params(s, e, 1.0), g.params(s, e)), "without a load nothing changes, whichever way the arm goes"
        up, down = (np.array([heavy.params(s, e, w) - g.params(s, e) for e in (e0, 110.0, 150.0)]) for w in (0.0, 1.0))
        assert np.abs(up[0]).max() < 1e-9 and np.abs(down[0]).max() < 1e-9, "standing stays as it is"
        assert (up[1:, k["SC_elevation"]] > 1.0).all() and (up[1:, k["SC_elevation"]] < 3.6).all(), "lifted, but not more than was measured"
        assert (down[1:, k["SC_elevation"]] > up[1:, k["SC_elevation"]]).all()
        assert (down[1:, k["ST_upward_rotation"]] > 1.5).all() and np.abs(up[1:, k["ST_upward_rotation"]]).max() < 1.5
        half = heavy.params(s, 110.0, 0.5)
        assert np.allclose(half, (heavy.params(s, 110.0, 0.0) + heavy.params(s, 110.0, 1.0)) / 2)


def test_a_loaded_press_goes_up_and_down_differently_and_closes_its_loop(model, press):
    sk, _, _ = model
    d, m0 = press
    G = ExerciseGenerator2(sk, d, ArmChain(sk, GirdleSolver(sk, thorax_of(sk), load=1.0)))
    way = np.array([G.way_at(f) for f in range(d["frame_count"])])
    assert (way[10:40] == 0).all() and (way[50:80] == 1).all() and ((way >= 0) & (way <= 1)).all()
    assert np.abs(np.diff(np.r_[way, way[0]])).max() < 0.2, "softly from one to the other, also from the last frame to the first"
    m = G.generate()
    c, _ = sc.check_skeleton(sk, m, d, thorax_of(sk))
    bad = [(r["id"], r["side"], r["value"]) for r in c.rows if r["level"] == "fail"]
    assert not bad, bad
    a, b = (rf.girdle_series(sk, sc.poses_from_motion(sk, q))["R"]["frames"] for q in (m, m0))
    assert a[25]["SC_elevation"] > b[25]["SC_elevation"] + 0.8 and a[64]["ST_upward_rotation"] > a[25]["ST_upward_rotation"] + 1.0
    assert b[64]["ST_upward_rotation"] == pytest.approx(b[25]["ST_upward_rotation"], abs=1e-6), "the unloaded way down is the way up"


def test_the_blade_starts_softly_and_the_guide_holds_above(model):
    """No kink where the arm leaves its resting place, no change from 30 degrees above it."""
    from hgpt_engine.girdle import SOFT_START
    sk, girdle, _ = model
    for s in "RL":
        e0 = girdle.side[s]["elev_rest"]
        E = e0 + np.arange(-10, SOFT_START + 30, 0.5)
        X = np.array([girdle.params(s, e) for e in E])
        rate = np.diff(X, axis=0) / 0.5
        assert np.abs(X[E <= e0]).max() < 1e-9
        assert np.abs(np.diff(rate, axis=0)).max() < 0.04        # degrees per degree, from one half degree to the next: before, the rate jumped by 0.25
        assert np.allclose([girdle.eased(s, e) for e in (e0 - 5, e0, e0 + SOFT_START, 120.0)], [e0 - 5, e0, e0 + SOFT_START, 120.0], atol=1e-9)
