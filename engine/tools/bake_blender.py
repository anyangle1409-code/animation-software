"""Put a finished case into an isolated Blender copy of the model and let Blender evaluate it: the independent witness of the played form.

    PYTHONPATH=<bpy> python3 tools/bake_blender.py CASE.json SOURCE.blend [--save OUT.blend] [--record DIR] [--equipment equipment.npz] [--moments 2]

What happens in the copy (the source file is opened, checked by its fingerprint and never saved):
* every visible mesh gets a new object with the played form: resting vertices, four bone weights, shapes with one curve each;
  the model's own mesh objects stay in the file, hidden, untouched;
* the armature gets one new action. Bones the engine moves get quaternion keys, so that Blender takes the same way between two frames as the
  exported file (Euler keys take a slightly different one: 0.2 mm at the finger tips of the male);
* helpers the engine owns get keys too and lose their own driver in the copy. All other helpers are left to Blender with the rotation mode,
  drivers and constraints they were built with, which makes them a real test of the engine's own rig evaluation. (The v0.2 bake forced every
  bone into quaternion mode and so silently switched off helpers that are driven through Euler angles.);
* dumbbells are separate objects with their own keys.

``--record DIR`` writes what Blender shows at every frame and between frames, in the same form as viewer/record.cjs, so the same checks read
both. Private data: never committed.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.case import Case                             # noqa: E402
from hgpt_engine.equipment_checks import equipment_pose       # noqa: E402
from hgpt_engine.export import equipment_parts, solid_parts   # noqa: E402
from hgpt_engine.gltf import C, continuous                    # noqa: E402
from hgpt_engine.ownership import followers                   # noqa: E402
from hgpt_engine.rotations import to_quat_wxyz                # noqa: E402

LINEAR = 1


def curve(block, path, index, frames, values):
    """One animation curve with straight lines between the keys."""
    ad = block.animation_data or block.animation_data_create()
    if ad.action is None:
        ad.action = bpy.data.actions.new(f"HGPT_{block.name}")
    fc = ad.action.fcurve_ensure_for_datablock(block, path, index=index)
    n = len(frames)
    fc.keyframe_points.add(n)
    fc.keyframe_points.foreach_set("co", np.column_stack([frames, values]).astype(np.float32).ravel())
    fc.keyframe_points.foreach_set("interpolation", np.full(n, LINEAR, np.int32))
    fc.update()


def played_object(r, tris, arm, order, frames, collection, colour):
    """A new mesh object with exactly the played form of one mesh."""
    me = bpy.data.meshes.new("PLAY_" + r.name)
    me.from_pydata([], [], [])
    me.vertices.add(len(r.base))
    me.vertices.foreach_set("co", r.base.astype(np.float32).ravel())
    me.loops.add(len(tris) * 3)
    me.loops.foreach_set("vertex_index", tris.astype(np.int32).ravel())
    me.polygons.add(len(tris))
    me.polygons.foreach_set("loop_start", np.arange(len(tris), dtype=np.int32) * 3)
    me.update(calc_edges=True)
    me.shade_smooth()
    mat = bpy.data.materials.new("PLAY_" + r.name)
    mat.diffuse_color = (*colour, 1)
    me.materials.append(mat)
    ob = bpy.data.objects.new("PLAY_" + r.name, me)
    collection.objects.link(ob)
    for b in np.unique(r.bones[r.weights > 0]):
        g = ob.vertex_groups.new(name=order[b])
        for k in range(r.bones.shape[1]):
            i = np.where((r.bones[:, k] == b) & (r.weights[:, k] > 0))[0]
            w = r.weights[i, k]
            for q in np.unique(w):
                g.add(i[w == q].tolist(), float(q), "ADD")
    m = ob.modifiers.new("Armature", "ARMATURE")
    m.object = arm
    K = r.curve.shape[1]
    if K and len(r.vertices):
        ob.shape_key_add(name="Basis", from_mix=False)
        for k in range(K):
            if not np.abs(r.shapes[k]).max() > 0:              # a shape that only turns the light: nothing to do in Blender
                continue
            kb = ob.shape_key_add(name=f"HGPT_SHAPE_{k + 1:02d}", from_mix=False)
            X = r.base.copy()
            X[r.vertices] += r.shapes[k]
            kb.data.foreach_set("co", X.astype(np.float32).ravel())
            kb.slider_min, kb.slider_max = -2.0, 2.0
            curve(me.shape_keys, f'key_blocks["{kb.name}"].value', 0, frames, r.curve[:, k])
    return ob


def animate_bones(case, arm, frames):
    """Keys for the bones the engine moves; the other helpers keep their own drivers and constraints."""
    st = case.stage
    keyed = ({n for b in st.bases for n in b} | set(st.ev.overrides) | set(followers(st.cfg or {}))) & set(st.pkg.bones)
    if arm.animation_data:
        if arm.animation_data.action:
            arm.animation_data.action = None                   # another movement saved in the source
        for d in list(arm.animation_data.drivers):
            if d.data_path.startswith("pose.bones") and d.data_path.split('"')[1] in keyed:
                arm.animation_data.drivers.remove(d)
    helpers = {d.data_path.split('"')[1] for d in (arm.animation_data.drivers if arm.animation_data else []) if d.data_path.startswith("pose.bones")} | {pb.name for pb in arm.pose.bones if pb.constraints}
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    B = {n: [] for n in keyed}
    for f in frames:
        P = st.pose(int(f))
        for n in keyed:
            b = st.pkg.bones[n]
            A = b.rest if b.parent is None else P[b.parent] @ np.linalg.inv(st.pkg.bones[b.parent].rest) @ b.rest
            B[n].append(np.linalg.inv(A) @ P[n])
    for n in sorted(keyed):
        pb, M = arm.pose.bones[n], np.array(B[n])
        base = f'pose.bones["{n}"].'
        for i in range(3):
            if np.abs(M[:, i, 3]).max() > 1e-9:
                curve(arm, base + "location", i, frames, M[:, i, 3])
        pb.rotation_mode = "QUATERNION"
        q = continuous([to_quat_wxyz(m[:3, :3]) for m in M])
        for i in range(4):
            curve(arm, base + "rotation_quaternion", i, frames, q[:, i])
    return sorted(keyed), sorted(helpers - keyed)


def dumbbells(case, equipment, frames, collection):
    out = []
    for s in case.solids:
        parts = equipment_parts(equipment) if equipment else solid_parts(case.solids[s])
        top = bpy.data.objects.new(f"PLAY_Dumbbell_{s}", None)       # a name of its own: a source file may hold dumbbells already
        collection.objects.link(top)
        top.rotation_mode = "QUATERNION"
        for p in parts:
            me = bpy.data.meshes.new(f"PLAY_Dumbbell_{s}_{p['name']}")
            me.from_pydata(p["P"].tolist(), [], p["T"].tolist())
            ob = bpy.data.objects.new(me.name, me)
            ob.parent = top
            collection.objects.link(ob)
        E = [equipment_pose(case.motion["equipment"][s], int(f)) for f in frames]
        c, q = np.array([e[0] for e in E]), continuous([to_quat_wxyz(e[1]) for e in E])
        for i in range(3):
            curve(top, "location", i, frames, c[:, i])
        for i in range(4):
            curve(top, "rotation_quaternion", i, frames, q[:, i])
        out.append((f"HGPT_Dumbbell_{s}", top))
    return out


def record(case, obs, arm, tops, folder, per, fps):
    """What Blender shows, moment by moment, written like viewer/record.cjs does."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    st, sc, keep = case.stage, bpy.context.scene, []
    names = [b.name for b in arm.pose.bones] + [n for n, _ in tops]
    meshes = []
    for k, (r, ob, T) in enumerate(obs):
        used = np.unique(T)                                   # skin that is always covered has no triangles, so no surface direction either
        new = np.full(len(r.base), -1)
        new[used] = np.arange(len(used))
        used.astype("<u4").tofile(folder / f"mesh{k}_vid.bin")
        new[T].astype("<u4").tofile(folder / f"mesh{k}_idx.bin")
        meshes.append({"name": r.name, "count": len(used), "numbered": True})
        keep.append(used)
    times = [f + k / per for f in range(st.n) for k in range(per) if f + k / per <= st.n - 1]
    seen, moments, F = {}, [], np.eye(4)
    F[:3, :3] = C
    for t in times:
        sc.frame_set(int(np.floor(t)), subframe=float(t - np.floor(t)))
        dg = bpy.context.evaluated_depsgraph_get()
        parts = []
        for k, (r, ob, T) in enumerate(obs):
            me = ob.evaluated_get(dg).data
            if len(me.vertices) != len(r.base):
                raise RuntimeError(f"{ob.name}: Blender changed the number of vertices")
            P, N = np.empty(len(r.base) * 3, np.float32), np.empty(len(r.base) * 3, np.float32)
            me.vertices.foreach_get("co", P)
            me.vertex_normals.foreach_get("vector", N)
            M = np.array(ob.evaluated_get(dg).matrix_world)
            P = (P.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
            key = (k, hashlib.blake2b(np.round(P * 1e6).astype(np.int64).tobytes(), digest_size=16).digest())
            if key not in seen:
                seen[key] = len(seen)
                (P[keep[k]] @ C.T).astype("<f4").tofile(folder / f"g{seen[key]}_P.bin")
                (N.reshape(-1, 3)[keep[k]] @ C.T).astype("<f4").tofile(folder / f"g{seen[key]}_N.bin")
            parts.append(seen[key])
        W = [np.array(b.matrix) for b in arm.evaluated_get(dg).pose.bones] + [np.array(o.evaluated_get(dg).matrix_world) for _, o in tops]
        moments.append({"f": round(t, 4), "parts": parts, "world": base64.b64encode(np.ascontiguousarray(np.stack([F @ w for w in W]).transpose(0, 2, 1)).astype("<f8").tobytes()).decode()})
    (folder / "index.json").write_text(json.dumps({"format": "hgpt.viewer_record/1", "by": f"Blender {bpy.app.version_string}", "title": case.label, "frames": st.n, "fps": fps, "duration": (st.n - 1) / fps, "nodes": names,
                                                   "errors": [], "meshes": meshes, "moments": moments}))
    return len(times), len(seen)


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(2, len(a) - 1) if a[i].startswith("--")}
    t0, case, src = time.time(), Case.load(a[0]), Path(a[1])
    st, fps = case.stage, int(case.motion.get("fps", 20))
    if hashlib.sha256(src.read_bytes()).hexdigest() != st.pkg.meta["source_sha256"]:
        sys.exit("this is not the source file the model package was made from")
    if "save" in opt and (Path(opt["save"]).exists() or Path(opt["save"]).resolve() == src.resolve()):
        sys.exit("the target exists already; checkpoints are never overwritten")
    bpy.ops.wm.open_mainfile(filepath=str(src), load_ui=False)
    arm, sc = bpy.data.objects[st.pkg.meta["armature"]], bpy.context.scene
    for ob in bpy.data.objects:                                                  # the model's own objects: kept, hidden, not evaluated
        if ob is not arm:
            ob.hide_viewport = ob.hide_render = True
    col = bpy.data.collections.new("HGPT_PLAYED_DRAFT")
    sc.collection.children.link(col)
    sc.render.fps, sc.render.fps_base, sc.frame_start, sc.frame_end = fps, 1.0, 0, st.n - 1
    frames = np.arange(st.n)
    engine, model = animate_bones(case, arm, frames)
    colour = {"body": (.72, .53, .42), "garment": (.06, .07, .09), "footwear": (.08, .08, .09), "hair": (.12, .08, .05)}
    obs = []
    for r in st.runtime.meshes.values():
        T = r.tris[st.visible_tris()] if r.name == st.body.name else r.tris
        obs.append((r, played_object(r, T, arm, st.pkg.order, frames, col, colour.get(r.role, (.5, .5, .5))), T))
    tops = dumbbells(case, opt.get("equipment"), frames, col)
    sc["hgpt_status"], sc["hgpt_case"], sc["hgpt_version"] = "DRAFT - not approved", case.label, case.version
    print(json.dumps({"bones_keyed_by_the_engine": len(engine), "helpers_left_to_blender": model, "meshes": [r.name for r, _, _ in obs], "seconds": round(time.time() - t0, 1)}), flush=True)
    if "record" in opt:
        n, d = record(case, obs, arm, tops, opt["record"], int(opt.get("moments", 2)), fps)
        print(f"recorded {n} moments, {d} different surfaces, {time.time() - t0:.0f} s", flush=True)
    if "save" in opt:
        sc.frame_set(0)
        bpy.ops.wm.save_as_mainfile(filepath=opt["save"], compress=True, copy=True)
        Path(opt["save"]).chmod(0o444)
        print("saved", opt["save"], round(Path(opt["save"]).stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main(sys.argv[1:]) if len(sys.argv) > 2 else sys.exit(__doc__)
