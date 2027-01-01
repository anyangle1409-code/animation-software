"""Muscle lines: they must go round bones, shorten and lengthen the right way, keep their tendons, and be reported when they cut through bone."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine import muscle_checks as ck  # noqa: E402
from hgpt_engine.coverage import FAST  # noqa: E402
from hgpt_engine.muscle_layer import MuscleLayer, _length, load_spec  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402


@pytest.fixture(scope="module")
def body():
    sk = synthetic.calibrated()
    th = thorax_of(sk)
    return sk, {s: MuscleLayer(sk, th, s) for s in "RL"}


def raised(sk, deg):
    """Both upper arms turned sideways and up by ``deg``, everything else at rest."""
    B, fwd = {}, np.asarray(sk.forward, float)
    way = np.sign(np.cross(fwd, [0, 0, -1.0]) @ sk.anatomical_right)
    for s in "RL":
        b = sk.side_bone("upperarm", s)
        R = sk.bones[b].rest[:3, :3]
        B[b] = R.T @ axis_angle(fwd, way * deg * (1 if s == "R" else -1)) @ R
    return sk.fk(B)


def test_every_muscle_has_its_resting_length_in_the_standing_pose(body):
    sk, M = body
    for n, q in M["R"].state(sk.fk({})).items():
        assert np.allclose(q["relative"], 1, atol=1e-9) and np.allclose(q["belly"], 1, atol=1e-9), n


def test_raising_the_arm_shortens_the_deltoid_and_stretches_the_back_muscles(body):
    sk, M = body
    a, b = (M["R"].state(raised(sk, d)) for d in (40, 80))
    side = next(m["name"] for m in M["R"].m if m["name"].startswith("deltoid") and ("lat" in m["name"] or "mid" in m["name"]))
    assert b[side]["relative"].max() < a[side]["relative"].max() < 1
    for n in ("latissimus_dorsi", "teres_major"):
        assert b[n]["relative"].min() > a[n]["relative"].min() > 1, n


def test_the_belly_takes_the_whole_change_and_the_tendon_none(body):
    sk, M = body
    S = M["R"].state(raised(sk, 60))
    for m in M["R"].m:
        q, belly = S[m["name"]], 1 - sum(m["tendon"])
        inside = (q["belly"] > 0.351) & (q["belly"] < 2.199)
        assert np.allclose((q["belly"][inside] * belly + sum(m["tendon"])), q["relative"][inside]), m["name"]


def test_lines_go_round_the_bones_and_a_straight_line_is_reported(body):
    sk, M = body
    P = raised(sk, 70)
    S = M["R"].state(P)
    cut = M["R"].penetration(P, S)
    assert max(v["depth_mm"] for v in cut.values()) < 0.5, cut
    longer = {n: _length(q["path"]).max() / np.linalg.norm(q["path"][:, -1] - q["path"][:, 0], axis=1).max() for n, q in S.items()}
    assert max(longer.values()) > 1.01, "at least one muscle really bends round something"
    # the known fault: a line drawn straight from bone to bone, through the ball of the upper arm
    n = "deltoid_middle" if "deltoid_middle" in S else next(m for m in S if m.startswith("deltoid"))
    gh, X = sk.landmark_world(P, "GH_R"), S[n]["path"].copy()
    u = np.array([0.0, 0.0, 1.0])
    X[:] = gh + np.linspace(-.05, .05, X.shape[1])[None, :, None] * u
    bad = M["R"].penetration(P, {**S, n: {**S[n], "path": X}})
    assert bad[n]["depth_mm"] > 15 and bad[n]["bone"] == "humeral head"


def test_both_sides_are_mirror_images(body):
    sk, M = body
    P = raised(sk, 60)
    a, b = (M[s].state(P) for s in "RL")
    for n in a:
        assert np.allclose(a[n]["relative"], b[n]["relative"], atol=2e-3), n


def test_asking_for_some_muscles_gives_exactly_the_same_lines(body):
    sk, M = body
    P, names = raised(sk, 75), ["latissimus_dorsi", "pectoralis_major_sternal"]
    every, some = M["L"].paths(P), M["L"].paths(P, only=names)
    assert sorted(some) == sorted(names)
    for n in names:
        assert np.array_equal(some[n], every[n]), n


def small(**change):
    """The muscle file cut down to the five muscles whose direction is known; ``change`` = {muscle: {field: value or None}}."""
    import json
    d, keep = json.loads(json.dumps(load_spec())), ck.LIFT + ck.LOWER
    d["muscles"] = [m for m in d["muscles"] if m["name"] in keep]
    for m in d["muscles"]:
        m["neighbours"] = [n for n in m["neighbours"] if n in keep]
        m["fibres"] = 2
        for k, v in change.get(m["name"], {}).items():
            m.pop(k) if v is None else m.update({k: v})
    return d


def placed(sk, M, deg, plane=30, turn=0):
    """Both arms lifted by ``deg`` in a plane ``plane`` degrees forward of straight sideways, the right one turned about itself by ``turn``; blade and collarbone at rest."""
    B, a = {}, np.radians(plane)
    for s in "RL":
        b, lat = sk.side_bone("upperarm", s), sk.anatomical_right * (1 if s == "R" else -1)
        out = np.cos(a) * lat + np.sin(a) * np.asarray(sk.forward, float)
        R, u = sk.bones[b].rest[:3, :3], (M[s].ejc - M[s].gh) / np.linalg.norm(M[s].ejc - M[s].gh)
        B[b] = R.T @ axis_angle(np.cross([0, 0, -1.0], out), deg) @ axis_angle(u, turn if s == "R" else 0) @ R
    return sk.fk(B)


class Lifting:
    """Both arms lifted from 86 to 104 degrees in the plane of the blade, 3 degrees from one moment to the next."""
    n = 4

    def __init__(self, body):
        self.sk, self.M = body

    def pose(self, t):
        return placed(self.sk, self.M, 86 + 6.0 * t)


def rows(cl, key):
    return {r["side"]: r for r in cl.rows if r["id"] == key}


def test_the_check_passes_the_real_muscle_file_and_states_what_it_looked_at(body):
    cl, series = ck.check_muscles(Lifting(body), workers=1, spec=small())
    assert [r["level"] for r in cl.rows] == ["ok"] * 6, [(r["id"], r["side"], r["value"], r["region"]) for r in cl.rows if r["level"] != "ok"]
    assert all(r["coverage"]["complete"] for r in cl.rows) and rows(cl, "muscle.bone")["left"]["coverage"]["subframes"] == 3
    assert len(series["R"]["relative_length"]["teres_major"]) == 7
    low = {s: series[s]["lever_arm_mm"] for s in "RL"}
    assert all(low[s][n] > 0 for s in "RL" for n in ck.LIFT) and all(low[s][n] < 0 for s in "RL" for n in ck.LOWER)


def test_a_muscle_drawn_through_the_joint_is_found(body):
    """The fault this check was written for: two back muscles did not know the ball of the upper arm as an obstacle and ran 12 to 16 mm deep through it."""
    blind = {"wrap": ["ribs"], "side": None}
    cl, _ = ck.check_muscles(Lifting(body), workers=1, spec=small(latissimus_dorsi=blind, teres_major=blind))
    for r in rows(cl, "muscle.bone").values():
        assert r["level"] == "fail" and r["value"] > 5 and r["region"] in ("broad back muscle", "muscle from the lower tip of the shoulder blade to the arm")


def test_a_line_that_slips_over_the_joint_in_one_half_frame_is_found(body, monkeypatch):
    sk, bad = body[0], 1.5
    want = Lifting(body).pose(bad)[sk.side_bone("upperarm", "L")]
    real = MuscleLayer.paths

    def slipping(self, pose, iterations=140, only=None):
        P = real(self, pose, iterations, only)
        if self.s == "L" and np.allclose(pose[sk.side_bone("upperarm", "L")], want):
            P["latissimus_dorsi"][1, 11:15] += [0, .02, 0]
        return P
    monkeypatch.setattr(MuscleLayer, "paths", slipping)
    cl, _ = ck.check_muscles(Lifting(body), workers=1, spec=small())
    r = rows(cl, "muscle.jump")
    assert r["right"]["level"] == "ok" and r["left"]["level"] == "fail" and r["left"]["frame"] == bad and r["left"]["region"] == "broad back muscle"
    # sampled frames alone cannot see it, and must not claim to have looked
    cl, _ = ck.check_muscles(Lifting(body), mode=FAST, step=2, workers=1, spec=small())
    assert not rows(cl, "muscle.jump") and not any(q["coverage"]["complete"] for q in cl.rows)


def test_muscles_that_pull_the_wrong_way_are_found(body):
    import json
    d = json.loads(json.dumps(small()).replace("deltoid_middle", "#").replace("teres_major", "deltoid_middle").replace("#", "teres_major"))
    cl, _ = ck.check_muscles(Lifting(body), workers=1, spec=d)
    assert {r["level"] for r in rows(cl, "muscle.pull").values()} == {"fail"}


@pytest.mark.parametrize("plane,turn", [(0, 30), (30, -60), (30, 0), (60, -30)])
def test_back_muscles_never_slip_over_the_joint(body, plane, turn):
    """A round ball cannot hold a line on one side. Before the side was fixed, fibres of the broad back muscle slipped from one side of the arm to the
    other between two moments (up to 53 mm) and then pulled the arm the wrong way."""
    sk, M = body
    names = ("latissimus_dorsi", "teres_major")

    def worst(layer):
        X = np.array([np.vstack(list(layer.paths(placed(sk, M, deg, plane, turn), only=names).values())) for deg in np.arange(60, 121, 4.0)])
        return np.linalg.norm(X[2:] - 2 * X[1:-1] + X[:-2], axis=3).max() * 1000
    assert worst(M["R"]) < 5
    if (plane, turn) == (30, 0):                                 # the same movement without the side: the line slips
        assert worst(MuscleLayer(sk, thorax_of(sk), "R", spec=small(latissimus_dorsi={"side": None}, teres_major={"side": None}))) > 12


def test_a_broken_muscle_file_is_refused(tmp_path):
    import json
    d = load_spec()
    k = [m["name"] for m in d["muscles"]].index("teres_major")
    for change, word in ((lambda m: m[k].update(side={"head": ["lat"]}), "side"), (lambda m: m[k].update(wrap=["ribs"]), "side"), (lambda m: m[0].update(tendon=[.5, .5]), "belly"), (lambda m: m[0].update(neighbours=["nobody"]), "neighbour"), (lambda m: m.append(m[0]), "duplicate"), (lambda m: m[0].pop("origin"), "origin")):
        q = json.loads(json.dumps(d))
        change(q["muscles"])
        (tmp_path / "m.json").write_text(json.dumps(q))
        with pytest.raises(ValueError, match=word):
            load_spec(tmp_path / "m.json")


def test_a_line_comes_down_little_by_little_when_the_blade_slides_out_from_under_it(body, monkeypatch):
    """The lower tip of the blade is led sideways under the broad back muscle, 2 mm from one moment to the next, close to the ribs and far off them.
    Taken as a small ball the tip let a fibre fall by 17 mm at once in a press; as a mound under the line it did so by 10 mm where the tip stood far off."""
    from hgpt_engine import muscle_layer as ml
    sk, M = body
    L, pose, n = M["R"], placed(sk, M, 90), ["latissimus_dorsi"]
    tip, W = L.W("AI"), L.W
    lat = sk.anatomical_right
    for off in (0.0, 0.02):
        X = []
        for side in np.arange(-.06, .0601, .002):
            monkeypatch.setattr(L, "W", lambda q, side=side, off=off: tip + side * lat + off * L.dirs["back"] if q == "AI" else W(q))
            X.append(L.paths(pose, only=n)[n[0]])
        monkeypatch.setattr(L, "W", W)
        X = np.array(X)
        jump = np.linalg.norm(X[2:] - 2 * X[1:-1] + X[:-2], axis=3).max() * 1000
        lift = np.linalg.norm(X - X[0], axis=3).max() * 1000
        print("tip further off mm", off * 1000, "largest jump mm", jump.round(2), "largest way mm", lift.round(1))
        assert jump < 2 and lift > 3                                             # it does go over the tip, and comes down evenly
    u = np.linspace(0, 1.2, 241)
    b = ml._bump(u)
    assert b[0] == 1 and b[u >= 1].max() == 0 and (np.diff(b) <= 0).all() and abs(b[1] - 1) < 2e-4 and b[u < 1][-1] < 2e-4


def test_a_line_passes_over_the_tip_of_the_blade_and_keeps_its_ends(body):
    sk, M = body
    L = M["R"]
    pose = placed(sk, M, 90)
    k = [m["name"] for m in L.m].index("latissimus_dorsi")
    X = L.paths(pose, only=["latissimus_dorsi"])["latissimus_dorsi"]
    blade = pose[L._bone("scapula")] @ np.linalg.inv(sk.bones[L._bone("scapula")].rest)
    tip, out = blade[:3, :3] @ L.W("AI") + blade[:3, 3], blade[:3, :3] @ L._blade_back()
    v = X - tip
    over, beside = v @ out, np.linalg.norm(v - (v @ out)[..., None] * out, axis=2)
    near = beside < 0.008
    print("points right over the tip", near.sum(), "lowest mm", (over[near].min() * 1000).round(1))
    assert near.any() and over[near].min() > 0.004                                # no line runs through the tip
    m = L.m[k]
    for end, bone, at in ((0, m["ob"], m["O"]), (-1, m["ib"], m["I"])):
        T = pose[bone] @ np.linalg.inv(sk.bones[bone].rest)
        assert np.abs(X[:, end] - (at @ T[:3, :3].T + T[:3, 3])).max() < 1e-9
