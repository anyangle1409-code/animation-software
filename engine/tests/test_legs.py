"""Legs under a moving pelvis, the body's balance, and the arm that is led by its upper arm (synthetic body): measured from landmarks, not from the solver's own report."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import balance as bl, legs  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine.arm import EVEN_TURN, ArmChain  # noqa: E402
from hgpt_engine.girdle import GirdleSolver  # noqa: E402
from hgpt_engine.ik import solve_pose  # noqa: E402
from hgpt_engine.rotations import axis_angle, unit  # noqa: E402

FORWARD, UP = np.array([0, -1.0, 0]), np.array([0, 0, 1.0])
KNEECAP = 0.575                                                  # metres above the floor: 75 mm above the synthetic rig's knee


def leg_skin(sk, bump=0.006, n=40):
    """Two round legs with a kneecap, feet and the top of the head as single points."""
    P, V, T = sk.fk({}), [], []
    z = np.arange(0.0, 1.0, 0.006)
    for s in "RL":
        H, K, A = (P[sk.side_bone(b, s)][:3, 3] for b in ("thigh", "shin", "foot"))
        c = np.array([np.interp(z, [A[2], K[2], H[2]], [A[i], K[i], H[i]]) for i in (0, 1)]).T
        a = np.linspace(0, 2 * np.pi, n, endpoint=False)
        front = np.maximum(np.cos(a), 0) ** 2
        r = 0.055 + bump * np.exp(-((z - KNEECAP) / 0.016) ** 2)[:, None] * front[None]
        base = sum(len(v) for v in V)
        V.append(np.stack([c[:, :1] + r * np.sin(a), c[:, 1:] - r * np.cos(a), np.repeat(z[:, None], n, 1)], 2).reshape(-1, 3))
        i, j = np.meshgrid(np.arange(len(z) - 1), np.arange(n), indexing="ij")
        q = lambda i, j: base + (i * n + j % n).ravel()
        T += [np.column_stack([q(i, j), q(i, j + 1), q(i + 1, j + 1)]), np.column_stack([q(i, j), q(i + 1, j + 1), q(i + 1, j)])]
        V.append(np.array([A + [0, 0.05, -A[2]], A + [0, -0.20, -A[2]]]))      # heel and toes
    V.append(np.array([[0, 0.02, 1.82]]))
    return np.vstack(V), np.vstack(T)


@pytest.fixture(scope="module", params=["_l", "_r"])
def body(request):
    sk = synthetic.calibrated(right_suffix=request.param)
    X, T = leg_skin(sk)
    found = legs.add_leg_landmarks(sk, X, T)
    return sk, X, found


def lateral(sk, s):
    return np.asarray(sk.anatomical_right, float) * (1 if s == "R" else -1)


# ---------------------------------------------------------------------------------------------- finding the knee
def test_the_knee_is_found_behind_the_kneecap_not_at_the_rigs_joint(body):
    sk, X, found = body
    P = sk.fk({})
    for s in "RL":
        c = np.array(found[s]["centre"])
        assert c[2] == pytest.approx(KNEECAP, abs=0.004), "level of the kneecap"
        assert found[s]["rig_joint_below_mm"] == pytest.approx(75, abs=4), "the rig's joint is reported, not moved"
        near = X[(np.abs(X[:, 2] - c[2]) < 0.004) & (np.sign(X[:, 0]) == np.sign(c[0]))]
        assert (near @ FORWARD).max() - c @ FORWARD == pytest.approx(legs.KNEE["behind_skin"] * 1.82, abs=0.0015)
        axis = np.array(found[s]["axis"])
        assert axis @ lateral(sk, s) > 0.98 and abs(axis @ unit(P[sk.side_bone("foot", s)][:3, 3] - P[sk.side_bone("thigh", s)][:3, 3])) < 1e-9
    assert (np.array(found["R"]["centre"]) * [-1, 1, 1]) == pytest.approx(np.array(found["L"]["centre"]), abs=1e-9)


def test_a_leg_without_a_kneecap_is_reported_not_guessed(body):
    sk = synthetic.calibrated()
    X, T = leg_skin(sk, bump=0.0)
    with pytest.raises(ValueError, match="no kneecap found"):
        legs.knee_from_skin(sk, X, T, "R")


def test_a_profile_without_leg_landmarks_says_what_to_do():
    with pytest.raises(ValueError, match="add_leg_landmarks"):
        legs.LegChain(synthetic.calibrated())


# ---------------------------------------------------------------------------------------------- the leg follows the hip
def place(chain, drop, back=0.0, out=0.0):
    """Both hips moved; returns the pose and the solver's reports."""
    sk = chain.sk
    world, heads, info = {}, {}, {}
    shift = -UP * drop - FORWARD * back + np.asarray(sk.anatomical_right, float) * out
    for s in "RL":
        d = chain.side[s]
        w, h, info[s] = chain.solve(s, d["M"].T @ d["H"] + shift)
        world.update(w)
        heads.update(h)
    pelvis = sk.bones["pelvis"]
    world["pelvis"], heads["pelvis"] = pelvis.rest[:3, :3], pelvis.rest[:3, 3] + shift
    return solve_pose(sk, world, heads)[1], info


def test_standing_is_reproduced_exactly(body):
    chain = legs.LegChain(body[0])
    P, _ = place(chain, 0.0)
    assert max(np.abs(P[b] - chain.rest[b]).max() for b in ("thigh_l", "shin_l", "foot_l", "toe_r", "shin_r")) < 1e-6


def test_feet_stay_joints_stay_closed_and_the_knee_bends_steadily(body):
    chain = legs.LegChain(body[0])
    sk, last = body[0], None
    for drop in np.arange(0.01, 0.44, 0.03):
        P, info = place(chain, drop, back=0.5 * drop)
        for s in "RL":
            for b in ("foot", "toe"):
                assert np.abs(P[sk.side_bone(b, s)] - chain.rest[sk.side_bone(b, s)]).max() < 1e-9, "feet are planted"
            m, r = legs.knee_series(sk, [P], s)
            assert max(m[0][k] for k in ("hip_gap", "knee_gap", "ankle_gap")) < 1e-3
            assert abs(m[0]["sideways"]) < 1.5, "the knee is a hinge"
            assert m[0]["flexion"] == pytest.approx(info[s]["knee_flexion"], abs=0.6), "measured from landmarks alone"
        now = info["R"]["knee_flexion"]
        assert info["L"]["knee_flexion"] == pytest.approx(now, abs=1e-6) and info["L"]["hip_outward_turn"] == pytest.approx(info["R"]["hip_outward_turn"], abs=1e-6)
        assert last is None or 2 < now - last < 40
        last = now
    assert last > 95


def test_a_bent_knee_points_over_the_toes_and_never_falls_inward(body):
    chain = legs.LegChain(body[0])
    for drop in (0.05, 0.15, 0.25, 0.35):
        P, info = place(chain, drop, back=0.5 * drop)
        for s in "RL":
            a0, a = chain.side[s]["aside0"] * 1000, info[s]["knee_outside_foot_mm"]
            assert min(a0, 0) - 1 < a < max(a0, 0) + 1
            if info[s]["knee_flexion"] > legs.BENT:
                sk = body[0]
                K, A, toe = sk.landmark_world(P, f"KJC_{s}"), P[sk.side_bone("foot", s)][:3, 3], P[sk.side_bone("toe", s)][:3, 3]
                f = unit((toe - A) * [1, 1, 0])
                assert abs((K - A) @ np.cross(UP, f)) < 1e-4


def test_a_hip_too_far_away_is_reported(body):
    chain = legs.LegChain(body[0])
    d = chain.side["R"]
    _, _, info = chain.solve("R", d["M"].T @ d["H"] + UP * 0.03)
    assert info["knee_flexion"] == 0 and 15 < info["short_mm"] < 31


def test_a_straight_drop_bends_hip_knee_and_ankle_the_natural_way(body):
    _, info = place(legs.LegChain(body[0]), 0.25, back=0.12)
    for s in "RL":
        assert info[s]["hip_flexion"] > 30 and info[s]["shin_forward"] > 5 and info[s]["knee_flexion"] > 60


def test_the_shins_turn_follows_the_measured_one():
    assert legs.shin_turn(0) == pytest.approx(0, abs=0.6) and legs.shin_turn(40) == pytest.approx(13.8, abs=1.6) and legs.shin_turn(130) == pytest.approx(22.4, abs=0.8)
    v = np.array([legs.shin_turn(b) for b in range(0, 161, 4)])
    assert (np.diff(v) >= -1e-9).all() and np.abs(np.diff(v, 2)).max() < 0.35, "no corners"


# ---------------------------------------------------------------------------------------------- balance
def test_the_shares_of_the_body_add_up():
    for k in (0, 1):
        assert sum(v[2][k] * (2 if p in bl.LIMBS else 1) for p, v in bl.PARTS.items()) == pytest.approx(100, abs=0.02)


@pytest.mark.parametrize("sex", ["male", "female"])
def test_the_weight_of_a_standing_body_lies_in_the_pelvis_over_the_feet(body, sex):
    sk, X, _ = body
    B = bl.Balance(sk, sex, X)
    c = B.centre(sk.fk({}))
    assert 0.53 < c[2] / 1.82 < 0.60 and abs(c[0]) < 1e-9
    heel, toes = B.support()
    assert heel < c @ FORWARD < toes and toes - heel == pytest.approx(0.25, abs=0.01)


def test_a_person_in_shoes_stands_on_the_soles(body):
    """The skin inside the shoe may be drawn back to fit its lining; the length on which the weight rests is that of the sole where it touches the floor."""
    sk, X, _ = body
    bare = bl.Balance(sk, "male", X)
    heel, toes = bare.support()
    P, drawn = sk.fk({}), np.asarray(X, float).copy()
    k = drawn[:, 2] < 0.10
    drawn[k] -= np.maximum(0, drawn[k] @ FORWARD - 0.05)[:, None] * FORWARD                                            # the front of the foot drawn back into the shoe
    short = bl.Balance(sk, "male", drawn)
    assert np.ptp(short.support()) < 0.6 * (toes - heel)
    shoes = []
    for s in "RL":
        a = P[sk.side_bone("foot", s)][:3, 3]
        l, w = np.meshgrid(np.linspace(heel - 0.02, toes + 0.03, 60), np.linspace(-0.045, 0.045, 9))
        V = np.zeros((l.size, 3)) + l.ravel()[:, None] * FORWARD
        V[:, 0], V[:, 2] = a[0] + w.ravel(), -0.03 + np.maximum(0, l.ravel() - (toes - 0.01)) * 0.6                     # thick sole, tip turned up
        shoes.append(V)
    B = bl.Balance(sk, "male", drawn, soles=shoes)
    lo, hi = B.support()
    assert lo == pytest.approx(heel - 0.02, abs=0.002) and toes - 0.012 < hi < toes + 0.002                             # without the turned-up tip
    assert lo < B.centre(sk.fk({})) @ FORWARD < hi


def test_leaning_forward_and_holding_something_moves_the_weight(body):
    sk, X, _ = body
    B, rest = bl.Balance(sk, "male", X), sk.fk({})
    c0 = B.centre(rest)
    X40 = np.eye(4)
    X40[:3, :3] = axis_angle([1.0, 0, 0], 40)                    # forward (the head goes to -Y)
    p = rest["pelvis"][:3, 3]
    X40[:3, 3] = p - X40[:3, :3] @ p
    legs_ = {b for b in sk.order if b.split("_")[0] in ("root", "pelvis", "thigh", "shin", "foot", "toe")}
    P = {b: (rest[b] if b in legs_ else X40 @ rest[b]) for b in sk.order}
    assert (P["head"][:3, 3] - rest["head"][:3, 3]) @ FORWARD > 0.3
    assert 0.12 < (B.centre(P) - c0) @ FORWARD < 0.25
    q = c0 + [0.3, -0.2, 0.5]
    assert B.centre(rest, loads=[(0.25, q)]) == pytest.approx((c0 + 0.25 * q) / 1.25)


def test_the_centre_of_a_volume():
    v = np.array([[x, y, z] for x in (0, 1.0) for y in (0, 2.0) for z in (0, 3.0)]) + [5, 0, 0]
    t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    assert bl.from_volume(v, t) == pytest.approx([5.5, 1.0, 1.5]) and bl.from_volume(v, t[:, ::-1]) == pytest.approx([5.5, 1.0, 1.5])


# ---------------------------------------------------------------------------------------------- the arm led by its upper arm
@pytest.fixture(scope="module")
def chain():
    sk = synthetic.calibrated(half_bone=True)
    g = GirdleSolver(sk, thorax_of(sk))
    grip = {s: {"handle_axis_hand": unit(np.array([0.12, 1.0, 0.05])), "handle_centre_hand": [0.08, 0.0, -0.03]} for s in "RL"}
    return ArmChain(sk, g, grip=grip, twist_share=EVEN_TURN)


def arm(chain, s, **kw):
    world, heads, info = chain.reach(s, **kw)
    P = solve_pose(chain.sk, world, heads)[1]
    W = lambda n: np.asarray(chain.sk.landmark_world(P, f"{n}_{s}"))
    a = chain.elbow_angles(s, P)
    assert a["elbow_gap_mm"] < 1e-3 and a["wrist_gap_mm"] < 1e-3
    return unit(W("EJC") - W("GH")), unit(W("WJCF") - W("EJCF")), a, info, P


@pytest.mark.parametrize("s", ["R", "L"])
@pytest.mark.parametrize("elevation,plane", [(0, 0), (30, 0), (85, 20), (60, 90), (15, 135)])
def test_the_upper_arm_goes_where_it_is_asked(chain, s, elevation, plane):
    u, f, a, info, _ = arm(chain, s, flexion=50, elevation=elevation, plane=plane, level_handle=False)
    out = lateral(chain.sk, s)
    e, p = math.radians(elevation), math.radians(plane)
    assert u == pytest.approx(-UP * math.cos(e) + (out * math.cos(p) + FORWARD * math.sin(p)) * math.sin(e), abs=1e-6)
    assert a["flexion"] == pytest.approx(50, abs=1.5)
    q = lambda n: np.asarray(chain.sk.landmark_world(chain.rest, n))
    trunk = unit((q("IJ") + q("C7")) / 2 - (q("PX") + q("T8")) / 2)                 # what is reported counts from the long axis of the rib cage (ISB), not from the plumb line
    assert info["elevation"] == pytest.approx(math.degrees(math.acos(-(u @ trunk))), abs=1e-6)


@pytest.mark.parametrize("s", ["R", "L"])
def test_the_crease_of_the_elbow_says_where_the_forearm_folds(chain, s):
    out = lateral(chain.sk, s)
    _, f, *_ = arm(chain, s, flexion=90, elevation=0, level_handle=False)
    assert f @ FORWARD > 0.95, "hanging arm: forward"
    _, f, *_ = arm(chain, s, flexion=90, elevation=0, crease=40, level_handle=False)
    assert math.degrees(math.atan2(f @ out, f @ FORWARD)) == pytest.approx(40, abs=14), "crease turned outward (the carrying angle is added)"
    _, f, *_ = arm(chain, s, flexion=90, elevation=90, plane=90, level_handle=False)
    assert f @ UP > 0.95, "arm held forward: up"
    _, f, *_ = arm(chain, s, flexion=90, elevation=90, plane=0, level_handle=False)
    assert f @ FORWARD > 0.95, "arm held to the side: forward"


@pytest.mark.parametrize("s", ["R", "L"])
def test_an_empty_hand_turns_as_far_as_asked(chain, s):
    for palm in (-40, 0, 35):
        _, _, a, info, _ = arm(chain, s, flexion=20, elevation=12, palm=palm)
        assert info["pronation"] == pytest.approx(palm, abs=0.2)


@pytest.mark.parametrize("s", ["R", "L"])
def test_a_leaning_trunk_lets_the_arms_hang_in_the_room(chain, s):
    lean = axis_angle([1.0, 0, 0], 70)
    u, _, _, _, _ = arm(chain, s, flexion=5, elevation=0, room=lean, directions="room", level_handle=False)
    assert lean @ u == pytest.approx(-UP, abs=1e-6)
    v, _, _, _, _ = arm(chain, s, flexion=5, elevation=0, room=lean, directions="trunk", level_handle=False)
    assert v == pytest.approx(-UP, abs=1e-6), "counted from the trunk the arm stays along it"
    with pytest.raises(ValueError):
        chain.reach(s, 5, 0, directions="world")


@pytest.mark.parametrize("s", ["R", "L"])
@pytest.mark.parametrize("yaw,lean", [(-90, 0), (0, 0), (0, 60), (25, 75)])
def test_a_handle_in_a_hanging_hand_is_level_in_the_room_and_points_where_asked(chain, s, yaw, lean):
    room = axis_angle([1.0, 0, 0], lean)
    *_, info, P = arm(chain, s, flexion=8, elevation=-8, handle_yaw=yaw, room=room, directions="room")       # upper arm a little inward: the forearm, 12 degrees outward of it, hangs plumb
    a = room @ np.array(info["handle_axis"])                     # towards the thumb end
    assert abs(a @ UP) < 1e-6 and abs(info["handle_off_level"]) < 1e-4 and abs(info["wrist_deviation"]) < 15
    out = lateral(chain.sk, s)
    assert a == pytest.approx(-out * math.cos(math.radians(yaw)) - FORWARD * math.sin(math.radians(yaw)), abs=1e-5)


@pytest.mark.parametrize("s", ["R", "L"])
def test_with_a_lying_forearm_the_handle_follows_the_turn_of_the_forearm(chain, s):
    """Arm raised to the side, forearm in the middle between palm up and palm down: the palm looks at the floor and the handle points forward. Curl with the
    palm turned up: the handle lies across. What cannot be met is reported, not hidden."""
    out = lateral(chain.sk, s)
    *_, info, _ = arm(chain, s, flexion=12, elevation=88, palm=0)
    a = np.array(info["handle_axis"])
    assert a @ FORWARD > 0.94 and abs(info["handle_off_level"]) < 15
    *_, info, _ = arm(chain, s, flexion=95, elevation=4, palm=-85)
    a = np.array(info["handle_axis"])
    assert a @ out > 0.94 and abs(info["handle_off_level"]) < 15
    *_, info, _ = arm(chain, s, flexion=80, elevation=4, handle_yaw=-90)
    assert abs(info["handle_off_level"]) > 30, "a handle along the forearm would need a wrist that bends sideways by a right angle"
