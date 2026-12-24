"""Blender as an independent witness, on a tiny rig made here: .blend -> model package -> played form -> Blender copy -> comparison.

The rig holds one of everything the real models use: an Euler bone the engine keys, a helper driven by an angle, a helper held by a
constraint, a follower the engine takes over from the model's own driver, a fixed shape and a driven shape.
"""
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
pytestmark = pytest.mark.skipif(importlib.util.find_spec("bpy") is None, reason="needs Blender as a Python module")
N = 13


def make(path):
    """Runs in a process of its own: builds and saves the small rig."""
    import bpy
    import synthetic
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    data = bpy.data.armatures.new("RIG")
    arm = bpy.data.objects.new("RIG", data)
    sc.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    trunk = data.edit_bones.new("trunk")
    trunk.head, trunk.tail = (0, 0, 0), (.25, 0, 0)
    for n in ("arm", "ref", "helper", "held", "follower"):
        b = data.edit_bones.new(n)
        b.head, b.tail, b.parent = (.25, 0, 0), (.5, 0, 0), trunk
    bpy.ops.object.mode_set(mode="OBJECT")
    for n in ("arm", "helper", "follower"):
        arm.pose.bones[n].rotation_mode = "XYZ"

    def drive(block, prop, index, expression):
        d = (block.driver_add(prop, index) if index is not None else block.driver_add(prop)).driver
        d.type, d.expression = "SCRIPTED", expression
        v = d.variables.new()
        v.name, v.type = "e", "ROTATION_DIFF"
        for t, bone in zip(v.targets, ("arm", "ref")):
            t.id, t.bone_target = arm, bone
    drive(arm.pose.bones["helper"], "rotation_euler", 2, "0.5 * e")
    drive(arm.pose.bones["follower"], "rotation_euler", 2, "0.2 * e")             # what the engine must switch off in the copy
    c = arm.pose.bones["held"].constraints.new("COPY_ROTATION")
    c.target, c.subtarget, c.owner_space, c.target_space, c.influence = arm, "arm", "LOCAL", "LOCAL", 0.5
    co, tris = synthetic.tube(rings=41, seg=24, radius=0.05, length=0.5)
    co = co[:, [2, 0, 1]]
    me = bpy.data.meshes.new("SKIN")
    me.from_pydata(co.tolist(), [], tris.tolist())
    ob = bpy.data.objects.new("SKIN", me)
    sc.collection.objects.link(ob)
    t = np.clip((co[:, 0] - 0.20) / 0.10, 0, 1)
    mid = np.exp(-((co[:, 0] - 0.27) / 0.03) ** 2)
    side = co[:, 1:] / 0.05
    W = {"arm": t * (1 - 0.6 * mid), "trunk": (1 - t) * (1 - 0.6 * mid), "helper": 0.6 * mid * (side[:, 0] > 0), "held": 0.6 * mid * (side[:, 0] <= 0) * (side[:, 1] > 0),
         "follower": 0.6 * mid * (side[:, 0] <= 0) * (side[:, 1] <= 0)}
    for n, w in W.items():
        g = ob.vertex_groups.new(name=n)
        for i in np.where(w > 1e-4)[0]:
            g.add([int(i)], float(w[i]), "ADD")
    m = ob.modifiers.new("Armature", "ARMATURE")
    m.object = arm
    ob.parent = arm
    ob.shape_key_add(name="Basis", from_mix=False)
    out = co * [0, 1, 1] / 0.05
    for name, where, size in (("shape", co[:, 0] > 0.42, 0.004), ("bulge", np.abs(co[:, 0] - 0.35) < 0.03, 0.010)):
        k = ob.shape_key_add(name=name, from_mix=False)
        k.data.foreach_set("co", (co + out * size * where[:, None]).astype(np.float32).ravel())
        if name == "shape":
            k.value = 1.0
        else:
            drive(k, "value", None, "min(1.0, e)")
    bpy.ops.wm.save_as_mainfile(filepath=str(path))


def tool(*a, ok=True):
    r = subprocess.run([sys.executable, *map(str, a)], capture_output=True, text=True, cwd=ROOT)
    assert (r.returncode == 0) == ok, r.stdout[-1500:] + r.stderr[-1500:]
    return r.stdout + r.stderr


def case_for(d, name, change=None, moved=("arm", "follower")):
    """Package -> movement -> played form -> case file; ``change`` edits the package first (a wrong belief about the model)."""
    from hgpt_engine.case import Case
    from hgpt_engine.press import dumbbell_axes
    from hgpt_engine.rotations import axis_angle, to_quat_wxyz
    from hgpt_engine.runtime import Runtime
    pkg = d / name
    pkg.mkdir()
    (pkg / "package.npz").write_bytes((d / "pkg/package.npz").read_bytes())
    t = (d / "pkg/package.json").read_text()
    (pkg / "package.json").write_text(change(t) if change else t)
    up = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N) / (N - 1))
    q = [to_quat_wxyz(axis_angle((0, 0, 1), 65 * u) @ axis_angle((0, 1, 0), 25 * u)) for u in up]          # bends and turns: not one of Blender's Euler axes alone
    eq = [{"centre": [0.6, 0.1 + 0.2 * u, 0], "axis": [1.0, 0, 0], "rotation": list(to_quat_wxyz(axis_angle((1, 0, 0), 30 * u) @ dumbbell_axes((1.0, 0, 0), (0, 0, 1.0))))} for u in up]
    dims = {"shape": "hex", "handle_radius": 0.016, "clear_length": 0.135, "head_length": 0.083, "head_circumradius": 0.0694}
    (d / f"{name}_motion.json").write_text(json.dumps({"fps": 20, "frames": [{"rot": {b: [float(v) for v in x] for b in moved}} for x in q], "equipment": {"R": {"definition": dims, "frames": eq}}}))
    spec = {"label": "small rig", "version": "test", "package": str(pkg), "motion": str(d / f"{name}_motion.json"),
            "adapter": {"static_keys": ["shape"], "ownership": {"engine_follower": {"bones": ["follower"], "follows": {"follower": "arm"}}}}}
    f = d / f"{name}.json"
    f.write_text(json.dumps(spec))
    Runtime.build(Case.load(f).stage, None, {"sigma": 0, "tolerance_mm": 0.02, "workers": 1, "rounds": 0}).save(d / f"{name}_run.npz")
    f.write_text(json.dumps({**spec, "runtime": str(d / f"{name}_run.npz")}))
    return f


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    d = tmp_path_factory.mktemp("blender")
    tool(__file__, d / "rig.blend")
    sha = hashlib.sha256((d / "rig.blend").read_bytes()).hexdigest()
    tool("tools/extract_model_blender.py", "--", d / "rig.blend", d / "pkg", "--name", "small", "--body", "SKIN")
    return d, sha


def compared(d, f):
    from hgpt_engine.case import Case
    from hgpt_engine.export_checks import check_export
    from hgpt_engine.player import RecordedViewer
    cl, _ = check_export(Case.load(f), RecordedViewer(d / f"{f.stem}_seen"))
    return cl


def test_blender_shows_the_played_form_exactly_and_the_source_stays_untouched(small):
    d, sha = small
    f = case_for(d, "good")
    said = tool("tools/bake_blender.py", f, d / "rig.blend", "--record", d / "good_seen", "--save", d / "copy.blend")
    assert '"helpers_left_to_blender": ["held", "helper"]' in said and '"bones_keyed_by_the_engine": 2' in said                       # arm and follower
    cl = compared(d, f)
    assert all(r["level"] == "ok" for r in cl.rows), [(r["id"], r["value"]) for r in cl.rows if r["level"] != "ok"]
    assert cl.summary()["coverage"] == "COMPLETE"
    assert hashlib.sha256((d / "rig.blend").read_bytes()).hexdigest() == sha and (d / "copy.blend").stat().st_mode & 0o222 == 0
    assert "never overwritten" in tool("tools/bake_blender.py", f, d / "rig.blend", "--save", d / "copy.blend", ok=False)


def test_a_wrong_belief_about_a_helper_is_exposed_by_blender(small):
    d, _ = small
    f = case_for(d, "wrong", lambda t: t.replace("0.5 * e", "0.7 * e"))
    tool("tools/bake_blender.py", f, d / "rig.blend", "--record", d / "wrong_seen")
    bad = {r["id"] for r in compared(d, f).rows if r["level"] == "fail"}
    assert any("shape" in i or "surface" in i or "position" in i for i in bad), bad


def test_a_follower_the_movement_forgot_does_not_get_its_old_driver_back(small):
    d, _ = small
    f = case_for(d, "forgot", moved=("arm",))
    assert '"helpers_left_to_blender": ["held", "helper"]' in tool("tools/bake_blender.py", f, d / "rig.blend", "--record", d / "forgot_seen")
    assert all(r["level"] == "ok" for r in compared(d, f).rows)                                                                          # moved once or not at all, never twice


def test_another_source_file_is_refused(small):
    d, _ = small
    other = d / "other.blend"
    other.write_bytes((d / "rig.blend").read_bytes() + b"\0")
    f = d / "good.json"
    if not f.exists():
        f = case_for(d, "good")
    assert "not the source file" in tool("tools/bake_blender.py", f, other, ok=False)


if __name__ == "__main__":
    make(sys.argv[1])
