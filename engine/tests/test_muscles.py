"""Muscle lines: they must go round bones, shorten and lengthen the right way, keep their tendons, and be reported when they cut through bone."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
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
    assert max(v["depth_mm"] for v in cut.values()) < 6, cut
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


def test_a_broken_muscle_file_is_refused(tmp_path):
    import json
    d = load_spec()
    for change, word in ((lambda m: m[0].update(tendon=[.5, .5]), "belly"), (lambda m: m[0].update(neighbours=["nobody"]), "neighbour"), (lambda m: m.append(m[0]), "duplicate"), (lambda m: m[0].pop("origin"), "origin")):
        q = json.loads(json.dumps(d))
        change(q["muscles"])
        (tmp_path / "m.json").write_text(json.dumps(q))
        with pytest.raises(ValueError, match=word):
            load_spec(tmp_path / "m.json")
