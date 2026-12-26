"""Recorded references: read exactly, compared fairly, never the source of a movement."""
import json
from pathlib import Path

import numpy as np
import pytest

from hgpt_engine import reference_clip as rc
from hgpt_engine import reference_compare as cmp
from hgpt_engine.exercise import poses_from_motion
from hgpt_engine.rotations import axis_angle, to_quat_wxyz
from synthetic import calibrated


def dumbbell(axis=2, length=0.3, wide=0.133, narrow=0.119, n=9):
    """Points of a box-like dumbbell, handle along the given axis."""
    g = np.stack(np.meshgrid(*[np.linspace(-.5, .5, n)] * 3, indexing="ij"), -1).reshape(-1, 3) * [wide, narrow, length]
    return np.roll(g, axis - 2, axis=1) + [0.01, -0.02, 0.03]


def recording(folder, sk, basis_of, frames=13, grow=None, extra=()):
    """A recording like that of the Blender tool, of a made-up skeleton."""
    folder.mkdir(parents=True, exist_ok=True)
    names = list(sk.order)
    B = np.array([[sk.fk(basis_of(f))[n] for n in names] for f in range(frames)])
    if grow:
        B[:, names.index(grow), :3, :3] *= 1.1
    np.save(folder / "bones.npy", B)
    np.save(folder / "bones_rest.npy", np.array([sk.bones[n].rest for n in names]))
    P, things = dumbbell(axis=0), {}
    hands = {s: names.index(sk.side_bone("hand", s)) for s in "RL"}
    for s in "RL":
        M = np.tile(np.eye(4), (frames, 1, 1))
        M[:, :3, 3] = B[:, hands[s], :3, 3] - P.mean(0)
        things |= {f"P|bell_{s}": P, f"T|bell_{s}": np.zeros((1, 3), int), f"M|bell_{s}": M}
    M = np.tile(np.eye(4), (frames, 1, 1))
    M[:, 0, 3] = 3.0
    things |= {"P|bench": P, "T|bench": np.zeros((1, 3), int), "M|bench": M}
    np.savez(folder / "things.npz", **things)
    (folder / "clip.json").write_text(json.dumps({"format": "hgpt.recorded_clip/1", "source_file": "made_up.blend", "source_sha256": "0" * 64, "fps": 20.0, "frames": list(range(frames)), "action": "Action",
                                                  "bones": names, "parents": [sk.bones[n].parent for n in names], "meshes": [{"name": m, "file": m, "vertices": v} for m, v in extra], "rigid": ["bell_R", "bell_L", "bench"]}))
    return rc.Clip(folder)


@pytest.fixture(scope="module")
def sk():
    return calibrated("_l")


def lift(sk, top=60.0, frames=13):
    """Both upper arms go up and come down again once."""
    def basis(f):
        a = top * np.sin(np.pi * f / (frames - 1)) ** 2
        return {sk.side_bone("upperarm", s): axis_angle([1, 0, 0], a) for s in "RL"}
    return basis


def test_the_poses_of_a_recording_come_back_exactly(sk, tmp_path):
    clip = recording(tmp_path / "a", sk, lift(sk))
    motion, notes = rc.motion_of(clip, sk, "press", "x", {"type": "dumbbell"})
    for f, P in enumerate(poses_from_motion(sk, motion)):
        for j, n in enumerate(clip.names):
            assert np.abs(P[n] - clip.bones[f, j]).max() < 1e-9
    assert notes["skeleton"]["same"] and not notes["bones_that_leave_their_joint_mm"] and not notes["bones_that_change_size"]
    assert motion["origin"] == "reference" and motion["frame_count"] == 13


def test_a_bone_that_changes_size_is_reported(sk, tmp_path):
    arm = sk.side_bone("upperarm", "R")
    motion, notes = rc.motion_of(recording(tmp_path / "a", sk, lift(sk), grow=arm), sk, "press", "x", {})
    assert notes["bones_that_change_size"] == {arm: pytest.approx(0.1, abs=1e-6)}
    assert all(abs(np.linalg.norm(q) - 1) < 1e-9 for f in motion["frames"] for q in f["rot"].values())


def test_a_recording_of_another_skeleton_is_refused(sk, tmp_path):
    clip = recording(tmp_path / "a", sk, lift(sk))
    clip.rest[clip.names.index(sk.side_bone("forearm", "R")), 0, 3] += 0.002
    assert not rc.fit(clip, sk)["same"]
    with pytest.raises(rc.ReferenceProblem, match="another skeleton"):
        rc.motion_of(clip, sk, "press", "x", {})


def test_the_dumbbell_is_found_in_the_right_hand_and_points_inwards(sk, tmp_path):
    motion, notes = rc.motion_of(recording(tmp_path / "a", sk, lift(sk)), sk, "press", "x", {"type": "dumbbell", "handle_radius": 0.016})
    assert set(motion["equipment"]) == {"R", "L"} and notes["equipment"]["bench"] == "not held"
    assert notes["equipment"]["bell_R"]["hand"] == "R" and notes["equipment"]["bell_R"]["size_mm"] == pytest.approx([133, 119, 300], abs=0.2)
    right = np.asarray(sk.anatomical_right)
    for s, sign in (("R", -1), ("L", 1)):
        for f in motion["equipment"][s]["frames"]:
            assert np.array(f["axis"]) @ right * sign > 0.99
        assert motion["equipment"][s]["definition"]["handle_radius"] == 0.016


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_the_axis_of_the_handle_does_not_depend_on_how_it_was_modelled(axis):
    P = dumbbell(axis)
    c, F, size = rc.dumbbell_frame(P)
    assert abs(F[:, 2] @ np.eye(3)[axis]) > 1 - 1e-9 and np.allclose(F.T @ F, np.eye(3)) and np.linalg.det(F) > 0
    assert np.allclose(c, P.mean(0)) and np.allclose(size, [0.133, 0.119, 0.3])


def test_a_reference_is_never_taken_as_a_source():
    rc.refuse({"origin": "engine"})
    rc.refuse({})
    with pytest.raises(rc.ReferenceProblem, match="never be their source"):
        rc.refuse({"origin": "reference"}, "this tool")


def test_every_tool_that_makes_something_from_a_movement_asks_first(tmp_path, monkeypatch):
    """Export, played form, hands of another movement and flesh: none of them starts from a recorded reference."""
    import importlib.util
    from types import SimpleNamespace
    from hgpt_engine.export import export_case
    tools = Path(__file__).resolve().parent.parent / "tools"

    def tool(name):
        spec = importlib.util.spec_from_file_location(name, tools / f"{name}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    reference = {"origin": "reference", "equipment": {}, "frames": []}
    case = SimpleNamespace(motion=reference, stage=SimpleNamespace(runtime=None))
    with pytest.raises(rc.ReferenceProblem):
        export_case(case, tmp_path / "x.glb")
    build = tool("build_runtime")
    monkeypatch.setattr(build.Case, "load", lambda p: case)
    with pytest.raises(rc.ReferenceProblem):
        build.main(["case.json", str(tmp_path / "x.npz")])
    (tmp_path / "motion.json").write_text(json.dumps(reference))
    with pytest.raises(rc.ReferenceProblem):
        tool("generate_motion").take_hands(tmp_path, tmp_path, [])
    source = (tools / "solve_tissue.py").read_text()
    assert source.index("refuse(m,") < source.index("make_evaluator(pkg"), "before anything is solved"
    assert not list(tmp_path.glob("x.*"))


def test_only_surfaces_recorded_point_by_point_are_used(sk, tmp_path):
    clip = recording(tmp_path / "a", sk, lift(sk), extra=[("body", 10), ("hair", 7)])
    np.save(tmp_path / "a" / "rest_body.npy", np.zeros((10, 3)))

    class Mesh:
        def __init__(self, name, n):
            self.name, self.n = name, n
    pkg = type("Package", (), {"meshes": [Mesh("body", 10), Mesh("hair", 9), Mesh("shoes", 4)]})
    use, stand, left = rc.surfaces(clip, pkg)
    assert list(use) == list(stand) == ["body"] and set(left) == {"hair", "shoes"}


def wave(rest=5, rise=20, hold=8, sink=30, times=2, low=100.0, high=600.0):
    s = lambda n: 0.5 - 0.5 * np.cos(np.pi * np.arange(n + 1) / n)
    one = np.r_[np.zeros(rest), s(rise), np.ones(hold), s(sink)[::-1]]
    return low + (high - low) * np.r_[np.tile(one, times), np.zeros(rest)]


def test_repetitions_and_their_tempo_are_found():
    h = wave()
    w = cmp.lifts(h)
    assert len(w) == 2
    t = cmp.timing(h, 20.0)
    assert t[0] == t[1] and t[0]["lowering_s"] > t[0]["raising_s"] > 0.7 and t[0]["at_the_top_s"] >= 8 / 20
    assert cmp.lifts(np.full(20, 3.0)) == []
    assert cmp.lifts(h[:30])[0][3] is None                       # a clip that ends at the top


def test_values_are_compared_at_equal_shares_whatever_the_tempo():
    for rise in (12, 40):
        h = wave(rise=rise)
        a, b, c, d = cmp.lifts(h)[0]
        v = cmp.at_shares(2 * h, h, a, b, (0, .5, 1))
        assert np.allclose(v, 2 * np.interp([0, .5, 1], [0, 1], [h[a], h[b]]), atol=2)
        assert np.allclose(cmp.at_shares(2 * h, h, c, d, (0, 1)), [2 * h[d], 2 * h[c]], atol=1e-6)


def test_two_movements_are_compared_and_put_against_published_ranges(sk, tmp_path):
    a, _ = rc.motion_of(recording(tmp_path / "a", sk, lift(sk, 60, 21), 21), sk, "press", "x", {})
    b, _ = rc.motion_of(recording(tmp_path / "b", sk, lift(sk, 60, 41), 41), sk, "press", "y", {})
    same = cmp.compare(sk, a, b)
    rows = {(r["measure"], r["side"], r["direction"]): r for r in same["rows"]}
    assert abs(rows["arm_raised", "R", "up"]["largest_difference"]) < 1.5         # the same way, half as fast
    assert same["timing"]["R"]["own"][0]["raising_s"] > 1.5 * same["timing"]["R"]["reference"][0]["raising_s"]
    p = rows["blade_up", "R", "up"]["published"]
    assert p["source"] == "mcclure_2001_scapula" and p["own_inside"][-1] is False  # this blade does not move at all, a living one does
    c, _ = rc.motion_of(recording(tmp_path / "c", sk, lift(sk, 45, 21), 21), sk, "press", "z", {})
    other = {(r["measure"], r["side"], r["direction"]): r for r in cmp.compare(sk, a, c)["rows"]}
    assert other["arm_raised", "R", "up"]["largest_difference"] < -8
    assert "Arm raised" in cmp.table(same) and "published" in cmp.table(same)


def test_the_turn_of_a_frame_survives_the_round_trip(sk):
    R = axis_angle([0.3, -0.5, 0.8], 200)
    assert np.allclose(rc.nearest_rotation(R * 1.3), R)
    assert abs(np.linalg.norm(to_quat_wxyz(R)) - 1) < 1e-12


def test_a_clip_that_stands_elsewhere_is_the_same_movement(sk, tmp_path):
    """The whole model lifted by 33 mm and moved aside is not a lifted shoulder."""
    a, _ = rc.motion_of(recording(tmp_path / "a", sk, lift(sk, 60, 21), 21), sk, "press", "x", {})
    root = np.eye(4)
    root[:3, 3] = [0.4, -0.1, 0.033]
    clip = recording(tmp_path / "b", sk, lift(sk, 60, 21), 21)
    clip.bones = root @ clip.bones
    np.savez(tmp_path / "b" / "things.npz", **{k: (root @ v if k.startswith("M|") else v) for k, v in np.load(tmp_path / "b" / "things.npz").items()})
    b, notes = rc.motion_of(clip, sk, "press", "y", {})
    assert notes["bones_that_leave_their_joint_mm"]
    assert max(abs(r["largest_difference"]) for r in cmp.compare(sk, a, b)["rows"]) < 0.11
