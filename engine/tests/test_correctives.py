"""Corrective shapes in pose space: right pose, no leak, no jump, faults of a rig's own shapes are found, blame is shared fairly."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import correctives as co  # noqa: E402
from hgpt_engine.correctives import ArmPose, CorrectiveSet, PoseSpace, recipe_basis  # noqa: E402
from hgpt_engine.rotations import axis_angle, rotation_angle  # noqa: E402


@pytest.fixture(scope="module")
def sk():
    return synthetic.calibrated()


def arm(sk, side="R", turn=0.0, **recipe):
    B = recipe_basis(sk, side, **recipe)
    if turn:                                                     # turn the upper arm about its own line
        b = sk.side_bone("upperarm", side)
        T = np.eye(4)
        T[:3, :3] = axis_angle([0, 1, 0], turn if side == "R" else -turn)
        B[b] = B[b] @ T
    return ArmPose.of(sk, sk.fk(B), side), B


def standing(sk, side="R"):
    return ArmPose.of(sk, sk.fk({}), side)


# ------------------------------------------------------------------ describing a pose
def test_a_pose_in_words_comes_out_as_described(sk):
    p, _ = arm(sk, elevation=100, forward=30, elbow_inside=120, collarbone_lift=12)
    tilt = abs(standing(sk).elevation - 20)                      # the ribs of the test body lean a little
    assert abs(p.elevation - 100) < tilt + 6 and abs(p.plane - 30) < 12
    assert rotation_angle(p.blade) == pytest.approx(12, abs=0.1)
    assert rotation_angle(p.collarbone) == pytest.approx(12, abs=0.8), "the collarbone is described by its line, a turn about itself does not count"
    s = standing(sk)
    assert (s.twist, s.swing, s.forearm) == (0, 0, 0) and rotation_angle(s.blade) < 1e-4


def test_turning_the_arm_changes_its_twist_and_nothing_else(sk):
    a, b = arm(sk, elevation=80, forward=30)[0], arm(sk, elevation=80, forward=30, turn=40)[0]
    d = dict(zip(co.COORDS, a.distance(b)))
    assert d["twist"] == pytest.approx(40, abs=1.5) and max(d[k] for k in ("direction", "blade", "collarbone")) < 1e-3
    assert d["elbow"] < 1.0


def test_left_and_right_arms_are_described_alike(sk):
    q = dict(elevation=120, forward=25, elbow_inside=100, collarbone_lift=10)
    assert arm(sk, "R", 25, **q)[0].distance(arm(sk, "L", 25, **q)[0]).max() < 0.5


def test_twist_stops_counting_where_it_has_no_meaning():
    up = lambda t: ArmPose([0, 1, 0.02], twist=t, swing=178)
    assert up(0).distance(up(170))[1] == 0, "straight overhead every twist is the same swing from another side"
    assert ArmPose([0, 0, 1], twist=0, swing=90).distance(ArmPose([0, 0, 1], twist=90, swing=90))[1] == 90


# ------------------------------------------------------------------ activation
@pytest.fixture(scope="module")
def space(sk):
    P = [arm(sk, elevation=e, forward=30, collarbone_lift=e / 10)[0] for e in (45, 75, 105, 135, 165)]
    return P, PoseSpace(P, standing(sk), scale={"direction": 32})


def test_exactly_one_at_its_own_pose_and_nothing_when_standing(space):
    P, S = space
    for i, p in enumerate(P):
        a, rec = S.weights(p)
        assert np.allclose(a, np.eye(len(P))[i], atol=1e-6) and rec["nearest"] == i and rec["inside"]
    a, rec = S.weights(S.standing)
    assert (a == 0).all() and rec["nearest"] == -1


def test_between_two_poses_it_is_a_straight_blend_without_jumps(sk, space):
    P, S = space
    W = np.array([S.weights(arm(sk, elevation=e, forward=30, collarbone_lift=e / 10)[0])[0] for e in np.arange(30, 170, 1.0)])
    assert W.min() >= 0 and W.sum(1).max() <= 1 + 1e-9
    assert np.abs(np.diff(W, axis=0)).max() < 0.06, "no jump from one degree to the next"
    mid = S.weights(arm(sk, elevation=90, forward=30, collarbone_lift=9)[0])[0]
    assert mid[1] == pytest.approx(0.5, abs=0.12) and mid[2] == pytest.approx(0.5, abs=0.12) and mid[[0, 3, 4]].max() < 0.1


def test_outside_its_poses_it_fades_instead_of_guessing(sk, space):
    P, S = space
    for far in (arm(sk, elevation=100, forward=150)[0], ArmPose(P[2].direction, twist=P[2].twist + 110, blade=P[2].blade, collarbone=P[2].collarbone, elbow=P[2].elbow)):
        a, rec = S.weights(far)
        assert (a == 0).all() and not rec["inside"] and rec["fade"] == 0


def test_a_turned_arm_is_not_mistaken_for_a_raised_arm(sk):
    """The usual trigger, the total angle between two bones, cannot tell these two poses apart. Pose space can."""
    ref = sk.fk({})[sk.side_bone("upperarm", "R")][:3, :3]
    total = lambda B: rotation_angle(ref.T @ sk.fk(B)[sk.side_bone("upperarm", "R")][:3, :3])
    raised, Br = arm(sk, elevation=125, forward=30)
    low = min(((abs(total(B) - total(Br)), p) for p, B in (arm(sk, elevation=75, forward=30, turn=t) for t in range(-150, 151, 3))), key=lambda q: q[0])
    assert low[0] < 2.5, "same total angle"
    S = PoseSpace([raised], standing(sk))
    assert S.weights(raised)[0][0] == pytest.approx(1) and S.weights(low[1])[0][0] < 0.05


def test_joints_a_shape_does_not_depend_on_are_ignored(sk):
    a, b = arm(sk, elevation=80, elbow_inside=90)[0], arm(sk, elevation=140, elbow_inside=90)[0]
    S = PoseSpace([a], standing(sk), uses=("elbow", "forearm"))
    assert S.weights(b)[0][0] > 0.9 and PoseSpace([a], standing(sk)).weights(b)[0][0] == 0


def test_same_pose_twice_is_refused(sk):
    p = arm(sk, elevation=80)[0]
    with pytest.raises(ValueError, match="same"):
        PoseSpace([p, p], standing(sk))
    with pytest.raises(ValueError, match="same"):
        PoseSpace([standing(sk)], standing(sk))


def test_shapes_reproduce_a_smooth_change_and_respect_their_limit(sk):
    E = np.arange(40, 171, 10.0)
    pose = lambda e: arm(sk, elevation=e, forward=30, collarbone_lift=e / 10)[0]
    shape = lambda e: np.column_stack([0.02 * np.sin(np.radians(e) * np.linspace(0.5, 1.5, 40)), np.zeros(40), np.full(40, 0.0002 * e)])
    C = CorrectiveSet(PoseSpace([pose(e) for e in E], standing(sk)), [shape(e) for e in E])
    err = [np.linalg.norm(C.at(pose(e))[0] - shape(e), axis=1).max() for e in np.arange(45, 170, 10.0)]
    assert max(err) < 0.0012, "poses that were never shown come out within about a millimetre"
    d, rec = C.at(standing(sk))
    assert np.abs(d).max() == 0 and rec["largest_mm"] == 0
    L = CorrectiveSet(PoseSpace([pose(90)], standing(sk)), [shape(90)], limit_m=0.005)
    d, rec = L.at(pose(90))
    assert np.linalg.norm(d, axis=1).max() <= 0.005 + 1e-12 and rec["limited"] > 0


# ------------------------------------------------------------------ a rig's own shapes, with planted faults
class Rig:
    """Four shapes on two rows of points (right and left): switched by the total angle of the upper arm, like many rigs do it."""

    def __init__(self, sk):
        self.sk = sk
        side = sk.anatomical_right
        self.P = np.vstack([side * 0.3 + [0, 0.01 * i, 1.4] for i in range(8)] + [-side * 0.3 + [0, 0.01 * i, 1.4] for i in range(8)])
        R, L = np.arange(16) < 8, np.arange(16) >= 8
        up = np.array([0, 0, 0.01])
        self.D = {"RAISED": np.outer(np.ones(16), up), "UNDO_R": np.outer(R, -up), "HELP_R": np.outer(R, 0.5 * up), "STUCK": np.outer(L, 0.4 * up)}
        self.mesh = SimpleNamespace(name="toy", key_drivers=dict.fromkeys(self.D, {}), keys=[{"name": k, "value": 0.0} for k in self.D], with_keys=self.with_keys)

    def with_keys(self, v):
        return self.P + sum((x * self.D[k] for k, x in v.items()), np.zeros_like(self.P))

    def pose(self, basis):
        return self.sk.fk(basis)

    def total(self, P, s):
        b = self.sk.side_bone("upperarm", s)
        return rotation_angle((P[b] @ np.linalg.inv(self.sk.bones[b].rest))[:3, :3])

    def key_values(self, mesh, P):
        r, l = self.total(P, "R"), self.total(P, "L")
        ramp = lambda x: float(np.clip((x - 40) / 40, 0, 1))
        return {"RAISED": ramp(max(r, l)), "UNDO_R": ramp(r), "HELP_R": ramp(r), "STUCK": 0.3}


def test_planted_faults_of_a_rig_are_found(sk):
    rig = Rig(sk)
    raise_ = [rig.pose(recipe_basis(sk, "R", elevation=e, forward=30)) for e in (30, 60, 90, 120)]
    turn = []
    for t in (0, 30, 60, 90, 120):
        T = np.eye(4)
        T[:3, :3] = axis_angle([0, 1, 0], t)
        turn.append(rig.pose({sk.side_bone("upperarm", "R"): T}))
    up = [ArmPose.of(sk, P, "R") for P in raise_[2:]]
    made = {k: {"side": "R", "poses": up, "why": "arm raised"} for k in ("RAISED", "UNDO_R", "HELP_R")}
    good = {r["key"]: r for r in co.audit_keys(sk, rig.mesh, rig, raise_, made)["keys"]}
    assert good["RAISED"]["frames_outside"] == 0 and good["RAISED"]["frames_active"] == 3
    a = co.audit_keys(sk, rig.mesh, rig, turn, made)
    bad = {r["key"]: r for r in a["keys"]}
    assert bad["RAISED"]["frames_outside"] == bad["RAISED"]["frames_active"] > 0, "the arm was only turned, never raised"
    assert "twist" in bad["RAISED"]["outside"] and "direction" in bad["RAISED"]["outside"]
    assert bad["RAISED"]["effect_outside_mm"] == pytest.approx(10)
    assert bad["STUCK"]["standing_mm"] == pytest.approx(1.2) and bad["RAISED"]["standing_mm"] == 0, "a shape that is on in the standing pose is reported"
    assert bad["RAISED"]["moves_other_side_mm"] == pytest.approx(10) and bad["UNDO_R"]["moves_other_side_mm"] == 0
    pair = {tuple(p["keys"]): p for p in a["pairs"]}
    assert pair[("RAISED", "UNDO_R")]["verdict"] == "work against each other" and pair[("HELP_R", "RAISED")]["verdict"] == "add up"


def test_one_raised_arm_that_moves_the_other_side_is_found(sk):
    rig = Rig(sk)
    B = {**recipe_basis(sk, "R", elevation=120), **recipe_basis(sk, "L", elevation=120)}
    left = [sk.side_bone(b, "L") for b in ("clavicle", "scapula", "upperarm", "forearm")]
    assert co.crosstalk(sk, rig, rig.mesh, B, left, "R") == {"RAISED": 10.0}


# ------------------------------------------------------------------ who caused it
def test_blame_is_shared_fairly():
    f = lambda on: 1.0 + 2.0 * ("a" in on) - 0.5 * ("b" in on) + 3.0 * ("a" in on and "c" in on)
    r = co.shares("abc", f)
    assert r["share"] == pytest.approx({"a": 3.5, "b": -0.5, "c": 1.5}), "what two do together is split between them"
    assert sum(r["share"].values()) == pytest.approx(r["with_all"] - r["without_any"])
    assert r["alone"]["c"] == 0 and r["removed_last"]["c"] == 3 and set(r["best"][0]) == {"b"}
    with pytest.raises(ValueError):
        co.shares("abcdefg", f)
