"""Signs, order, side and frame of reference of every shoulder and elbow angle, against what an anatomist would see (synthetic body).

Nothing here repeats the engine's own angle formulas: a bone is turned about a line of the body, and the direction in which one of its points goes
says what the sign of the angle has to be.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine.isb import Frames, clavicle_axial_rotation, isb_basis  # noqa: E402
from hgpt_engine.reference import girdle_series  # noqa: E402
from hgpt_engine.rotations import axis_angle, unit  # noqa: E402

FORWARD, UP = np.array([0, -1.0, 0]), np.array([0, 0, 1.0])       # of the synthetic body, as of both models


@pytest.fixture(scope="module", params=["_l", "_r"])
def sk(request):
    return synthetic.calibrated(right_suffix=request.param)


def turn(sk, pose, bone, axis, deg, about):
    """The pose with one bone (and what hangs on it) turned about a line of the body."""
    X = np.eye(4)
    X[:3, :3] = axis_angle(unit(axis), deg)
    X[:3, 3] = np.asarray(about) - X[:3, :3] @ np.asarray(about)
    below, out = {bone}, dict(pose)
    for b in sk.order:
        if sk.bones[b].parent in below:
            below.add(b)
    for b in below:
        out[b] = X @ np.asarray(pose[b])
    return out


def lateral(sk, s):
    return np.asarray(sk.anatomical_right, float) * (1 if s == "R" else -1)


def moved(sk, a, b, name, way):
    return float((sk.landmark_world(b, name) - sk.landmark_world(a, name)) @ way)


@pytest.mark.parametrize("s", ["R", "L"])
def test_the_suffix_of_a_side_is_the_anatomical_one(sk, s):
    rest = sk.fk({})
    for n in ("SC", "AC", "GH", "EJC", "WJC"):
        assert (sk.landmark_world(rest, f"{n}_{s}") - sk.landmark_world(rest, "IJ")) @ lateral(sk, s) > 0
        assert sk.landmarks[f"{n}_{s}"].bone.endswith(sk.right_suffix if s == "R" else sk.left_suffix)
    assert np.cross(FORWARD, UP) @ lateral(sk, "R") > 0.99, "seen from behind, the right side is on the right"


CASES = [  # angle, bone, axis (in words of the body), landmark that must move, direction it must move in when the angle grows
    ("SC", "retraction", "clavicle", "up", "ACC", "back"), ("SC", "elevation", "clavicle", "forward", "ACC", "up"),
    ("ST", "upward_rotation", "scapula", "blade_normal", "AI", "lateral"), ("ST", "posterior_tilt", "scapula", "spine_line", "SA", "back"),
    ("ST", "internal_rotation", "scapula", "up", "AA", "forward")]


@pytest.mark.parametrize("s", ["R", "L"])
@pytest.mark.parametrize("group,angle,bone,axis,point,way", CASES)
def test_a_positive_angle_moves_the_bone_the_way_its_name_says(sk, s, group, angle, bone, axis, point, way):
    rest = sk.fk({})
    p = lambda n: np.asarray(sk.landmark_world(rest, f"{n}_{s}"))
    about = p("SC") if bone == "clavicle" else p("AC")
    lines = {"up": UP, "forward": FORWARD, "spine_line": p("AA") - p("TS"), "blade_normal": np.cross(p("AA") - p("TS"), p("AI") - p("TS"))}
    ways = {"up": UP, "back": -FORWARD, "forward": FORWARD, "lateral": lateral(sk, s)}
    a0 = Frames(sk, rest, s).all_angles()[group][angle]
    for deg in (6.0, -6.0):
        P = turn(sk, rest, sk.side_bone(bone, s), lines[axis], deg, about)
        change = Frames(sk, P, s).all_angles()[group][angle] - a0
        assert abs(change) > 3.0, "the turn is seen by this angle"
        about_point = p("SC") if bone == "clavicle" else p("TS") if point == "AA" else p("AC")
        rel = lambda Q: np.asarray(sk.landmark_world(Q, f"{point}_{s}")) - (np.asarray(sk.landmark_world(Q, f"TS_{s}")) if point == "AA" else about_point)
        assert np.sign(change) == np.sign((rel(P) - rel(rest)) @ ways[way]), (angle, deg)


@pytest.mark.parametrize("s", ["R", "L"])
def test_the_collarbone_rolls_backward_when_its_upper_edge_goes_back(sk, s):
    rest = sk.fk({})
    F0, axis = Frames(sk, rest, s), sk.landmark_world(rest, f"ACC_{s}") - sk.landmark_world(rest, f"SC_{s}")
    for deg in (12.0, -12.0):
        P = turn(sk, rest, sk.side_bone("clavicle", s), axis, deg, sk.landmark_world(rest, f"SC_{s}"))
        r = clavicle_axial_rotation(F0, Frames(sk, P, s))
        assert abs(r) == pytest.approx(12.0, abs=1e-6)
        assert np.sign(r) == np.sign(moved(sk, rest, P, f"CLAVSUP_{s}", -FORWARD))


@pytest.mark.parametrize("s", ["R", "L"])
def test_the_arm_is_raised_from_hanging_and_its_plane_counts_from_the_side(sk, s):
    rest = sk.fk({})
    g, b, F0 = np.asarray(sk.landmark_world(rest, f"GH_{s}")), sk.side_bone("upperarm", s), Frames(sk, rest, s)
    M, T = isb_basis(sk, s), F0.thorax
    u = unit(np.asarray(sk.landmark_world(rest, f"EJC_{s}")) - g)
    for plane, elevation in ((0, 90), (90, 90), (40, 60), (30, 150), (-20, 45)):
        q, e = np.radians(plane), np.radians(elevation)
        want = M.T @ T @ np.array([np.sin(e) * np.sin(q), -np.cos(e), np.sin(e) * np.cos(q)])       # out to the side, then forward
        P = turn(sk, rest, b, np.cross(u, want), np.degrees(np.arccos(np.clip(u @ want, -1, 1))), g)
        a = Frames(sk, P, s).humerothoracic()
        assert a["elevation"] == pytest.approx(elevation, abs=1e-6) and a["plane_of_elevation"] == pytest.approx(plane, abs=1e-6)
    if True:                                                      # raising to the side carries the elbow outward and up
        q = turn(sk, rest, b, np.cross(u, lateral(sk, s)), 30, g)
        assert moved(sk, rest, q, f"EJC_{s}", UP) > 0 and moved(sk, rest, q, f"EJC_{s}", lateral(sk, s)) > 0


@pytest.mark.parametrize("s", ["R", "L"])
def test_the_elbow_bends_the_hand_forward_and_up(sk, s):
    rest = sk.fk({})
    e = np.asarray(sk.landmark_world(rest, f"EJC_{s}"))
    h = np.asarray(sk.landmark_world(rest, f"EL_{s}")) - np.asarray(sk.landmark_world(rest, f"EM_{s}"))
    a0 = Frames(sk, rest, s).elbow()["flexion"]
    grew = []
    for deg in (40.0, -40.0):
        P = turn(sk, rest, sk.side_bone("forearm", s), h, deg, e)
        if Frames(sk, P, s).elbow()["flexion"] > a0:
            grew.append(P)
    assert len(grew) == 1
    assert moved(sk, rest, grew[0], f"WJC_{s}", FORWARD) > 0.05 and moved(sk, rest, grew[0], f"WJC_{s}", UP) > 0.02


@pytest.mark.parametrize("s", ["R", "L"])
def test_three_turns_at_once_come_back_in_the_published_order(sk, s):
    """Shoulder blade and collarbone: first about the trunk's vertical, then about the new forward axis, then about the bone's own long axis (Y-X-Z)."""
    rest = sk.fk({})
    M, F0 = isb_basis(sk, s), Frames(sk, rest, s)
    c, d = lambda a: np.cos(np.radians(a)), lambda a: np.sin(np.radians(a))
    Y = lambda a: np.array([[c(a), 0, d(a)], [0, 1, 0], [-d(a), 0, c(a)]])
    X = lambda a: np.array([[1, 0, 0], [0, c(a), -d(a)], [0, d(a), c(a)]])
    Z = lambda a: np.array([[c(a), -d(a), 0], [d(a), c(a), 0], [0, 0, 1]])
    want = {"internal_rotation": 24.0, "upward_rotation": 37.0, "posterior_tilt": 9.0}
    R = F0.thorax @ Y(want["internal_rotation"]) @ X(-want["upward_rotation"]) @ Z(want["posterior_tilt"])
    D = M.T @ R @ F0.scapula.T @ M
    v = np.array([D[2, 1] - D[1, 2], D[0, 2] - D[2, 0], D[1, 0] - D[0, 1]])
    P = turn(sk, rest, sk.side_bone("scapula", s), v, np.degrees(np.arccos((np.trace(D) - 1) / 2)), sk.landmark_world(rest, f"AC_{s}"))
    got = Frames(sk, P, s).scapulothoracic()
    for k, x in want.items():
        assert got[k] == pytest.approx(x, abs=1e-6)
    assert abs(Frames(sk, P, s).thorax - F0.thorax).max() < 1e-12


def test_angles_belong_to_the_trunk_not_to_the_room(sk):
    """The whole body turned and bent over: every angle stays, so no angle is read in the room by mistake."""
    rest = sk.fk({})
    P = rest
    for s in "RL":
        P = turn(sk, P, sk.side_bone("scapula", s), np.array([.3, .5, .8]), 14, sk.landmark_world(rest, f"AC_{s}"))
        P = turn(sk, P, sk.side_bone("upperarm", s), np.array([.6, -.7, .2]), 65, sk.landmark_world(P, f"GH_{s}"))
        P = turn(sk, P, sk.side_bone("forearm", s), np.array([.9, .1, .3]), 48, sk.landmark_world(P, f"EJC_{s}"))
    X = np.eye(4)
    X[:3, :3], X[:3, 3] = axis_angle(unit(np.array([.2, .9, -.4])), 71), [.4, -.2, .1]
    Q = {b: X @ np.asarray(W) for b, W in P.items()}
    a, b = girdle_series(sk, [P]), girdle_series(sk, [Q])
    for s in "RL":
        for k, v in a[s]["frames"][0].items():
            assert b[s]["frames"][0][k] == pytest.approx(v, abs=1e-6), k


def test_left_and_right_give_the_same_numbers_for_mirrored_poses(sk):
    rest = sk.fk({})
    out = {}
    for s in "RL":
        k = lateral(sk, s)
        w = lambda v: np.asarray(v, float) @ np.vstack([FORWARD, UP, k])                 # the same words for both sides ...
        sign = 1 if s == "R" else -1                                                        # ... and the opposite sense of turning
        P = turn(sk, rest, sk.side_bone("clavicle", s), w([.2, .9, .1]), 11 * sign, sk.landmark_world(rest, f"SC_{s}"))
        P = turn(sk, P, sk.side_bone("scapula", s), w([.7, .2, .4]), 23 * sign, sk.landmark_world(P, f"AC_{s}"))
        P = turn(sk, P, sk.side_bone("upperarm", s), w([.5, -.1, .8]), 57 * sign, sk.landmark_world(P, f"GH_{s}"))
        out[s] = Frames(sk, P, s).all_angles()
    for g, q in out["R"].items():
        for k, v in q.items():
            assert out["L"][g][k] == pytest.approx(v, abs=1e-6), (g, k)
