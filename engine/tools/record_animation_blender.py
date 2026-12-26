"""Record the animation that a .blend file already contains, exactly as Blender shows it (read-only).

    python3 record_animation_blender.py -- MODEL.blend OUT_DIR [--armature NAME] [--meshes A,B,C] [--skip PREFIX,PREFIX] [--frames 0-159] [--part 1/4]
    python3 record_animation_blender.py -- --join OUT_DIR 4

This is how a press made by hand becomes a *reference*: the engine can measure it with the same checks as a motion of its own and compare the two.
Nothing recorded here is ever used to make a motion.

``OUT_DIR/clip.json``         file and its SHA-256, frame rate, frames, bones, meshes with their modifiers, objects that move without a skin (dumbbells)
``OUT_DIR/bones.npy``         (frames, bones, 4, 4) pose of every bone in world space, ``bones_rest.npy`` the same for the resting skeleton
``OUT_DIR/verts_<mesh>.npy``  (frames, vertices, 3) after all modifiers; parts that a mask hides under clothes are recorded as well
``OUT_DIR/rest_<mesh>.npy``   the same surface standing: every bone at rest, no action, the same modifiers; shapes that the animation switches are off
``OUT_DIR/tris_<mesh>.npy``   triangles, ``keys_<mesh>.npy`` value of every shape key per frame
``OUT_DIR/things.npz``        shape of every rigid object and its pose per frame

``--part 1/4`` records every fourth frame into a file set of its own, so that four processes can share the work; ``--join`` puts them together.
Recordings contain the model's geometry: PRIVATE. The source file is opened and never saved.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np


def option(a, flag, default=None):
    return a[a.index(flag) + 1] if flag in a else default


def join(out, n):
    parts = [json.loads((out / f"clip.{k}of{n}.json").read_text()) for k in range(1, n + 1)]
    frames = [f for p in parts for f in p["frames"]]
    order = np.argsort(frames)
    names = ["bones"] + [f"{a}_{m['file']}" for m in parts[0]["meshes"] for a in ("verts", "keys")]
    for name in names:
        A = [np.load(out / f"{name}.{k}of{n}.npy") for k in range(1, n + 1)]
        if A[0].ndim > 1:
            np.save(out / f"{name}.npy", np.concatenate(A)[order])
    T = [np.load(out / f"things.{k}of{n}.npz") for k in range(1, n + 1)]
    np.savez_compressed(out / "things.npz", **{q: (np.concatenate([t[q] for t in T])[order] if q.startswith("M|") else T[0][q]) for q in T[0].files})
    clip = {**parts[0], "frames": [frames[i] for i in order]}
    if len(set(clip["frames"])) != len(frames) or sorted(frames) != list(range(min(frames), max(frames) + 1)):
        raise SystemExit("the parts do not give a complete, unbroken run of frames")
    (out / "clip.json").write_text(json.dumps(clip, indent=1))
    for k in range(1, n + 1):                                    # only files written by this tool, by their full names
        for name in names:
            (out / f"{name}.{k}of{n}.npy").unlink()
        (out / f"things.{k}of{n}.npz").unlink()
        (out / f"clip.{k}of{n}.json").unlink()
    print("joined", len(frames), "frames")


def main(a):
    if "--join" in a:
        i = a.index("--join")
        return join(Path(a[i + 1]), int(a[i + 2]))
    import bpy
    src, out = a[0], Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=src, load_ui=False)
    sc = bpy.context.scene
    lo, hi = (int(v) for v in option(a, "--frames", f"{sc.frame_start}-{sc.frame_end}").split("-"))
    part, parts = (int(v) for v in option(a, "--part", "1/1").split("/"))
    frames = list(range(lo, hi + 1))[part - 1::parts]
    tag = "" if parts == 1 else f".{part}of{parts}"
    skip = tuple(v for v in option(a, "--skip", "").split(",") if v)
    want = [v for v in option(a, "--meshes", "").split(",") if v]
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    arm = bpy.data.objects[option(a, "--armature")] if "--armature" in a else max(arms, key=lambda o: len(o.data.bones))
    seen = [o for o in bpy.data.objects if o.type == "MESH" and (o.name in want if want else not o.hide_render and not o.name.startswith(skip or ("\0",)))]

    def follows_skeleton(o):
        """Bends with the body: an armature of its own, or bound to the surface of a mesh that has one."""
        for m in o.modifiers:
            if m.type == "ARMATURE" and m.object or m.type in ("SURFACE_DEFORM", "MESH_DEFORM") and getattr(m, "target", getattr(m, "object", None)):
                return True
        return False
    soft, rigid = [o for o in seen if follows_skeleton(o)], [o for o in seen if not follows_skeleton(o)]
    for o in bpy.data.objects:                                   # what is not recorded need not be worked out
        if o.type == "MESH" and o not in seen:
            o.hide_viewport = True
    masks = {}
    for o in soft:
        masks[o.name] = [m.name for m in o.modifiers if m.type == "MASK"]
        for m in o.modifiers:
            if m.type == "MASK":
                m.show_viewport = False
            else:
                m.show_viewport = m.show_render                  # as in the finished pictures
    safe = lambda n: "".join(c if c.isalnum() or c in "-_" else "_" for c in n)
    bones = [b.name for b in arm.data.bones]
    B = np.empty((len(frames), len(bones), 4, 4))

    def surface(o, dg):
        """(points in world space, triangles) after all modifiers."""
        e = o.evaluated_get(dg)
        me = e.to_mesh()
        X = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", X)
        M = np.array(e.matrix_world)
        me.calc_loop_triangles()
        T = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", T)
        e.to_mesh_clear()
        return (X.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]).astype(np.float32), T.reshape(-1, 3)
    V, K, thing = {}, {o.name: [] for o in soft}, {o.name: [] for o in rigid}
    for i, f in enumerate(frames):
        sc.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        A = arm.evaluated_get(dg)
        W = np.array(A.matrix_world)
        for j, n in enumerate(bones):
            B[i, j] = W @ np.array(A.pose.bones[n].matrix)
        for o in soft:
            X, T = surface(o, dg)
            if o.name not in V:
                V[o.name] = np.empty((len(frames), *X.shape), np.float32)
                if part == 1:
                    np.save(out / f"tris_{safe(o.name)}.npy", T)
            V[o.name][i] = X
            keys = o.evaluated_get(dg).data.shape_keys
            K[o.name].append([k.value for k in keys.key_blocks] if keys else [])
        for o in rigid:
            thing[o.name].append(np.array(o.evaluated_get(dg).matrix_world))
    if part == 1:                                                # the standing model; changed in memory only
        action = arm.animation_data.action.name if arm.animation_data and arm.animation_data.action else None
        if arm.animation_data:
            arm.animation_data.action = None
        for b in arm.pose.bones:
            b.matrix_basis.identity()
        for o in soft:
            ks = o.data.shape_keys
            if ks and ks.animation_data and ks.animation_data.action:
                ks.animation_data.action = None
                for k, v in zip(ks.key_blocks, np.ptp(np.array(K[o.name]), axis=0)):
                    if v > 1e-6:
                        k.value = 0.0
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        for o in soft:
            np.save(out / f"rest_{safe(o.name)}.npy", surface(o, dg)[0])
    np.save(out / f"bones{tag}.npy", B)
    if part == 1:
        np.save(out / "bones_rest.npy", np.array([np.array(arm.matrix_world) @ np.array(arm.data.bones[n].matrix_local) for n in bones]))
    rec = []
    for o in soft:
        np.save(out / f"verts_{safe(o.name)}{tag}.npy", V[o.name])
        np.save(out / f"keys_{safe(o.name)}{tag}.npy", np.array(K[o.name], np.float32))
        rec.append({"name": o.name, "file": safe(o.name), "vertices": int(V[o.name].shape[1]), "vertices_in_file": len(o.data.vertices), "hidden_by": masks[o.name],
                    "modifiers": [{"name": m.name, "type": m.type, "on": bool(m.show_viewport)} for m in o.modifiers],
                    "shape_keys": [k.name for k in o.data.shape_keys.key_blocks] if o.data.shape_keys else []})
    shapes = {}
    for o in rigid:
        P = np.empty(len(o.data.vertices) * 3, np.float32)
        o.data.vertices.foreach_get("co", P)
        o.data.calc_loop_triangles()
        T = np.empty(len(o.data.loop_triangles) * 3, np.int32)
        o.data.loop_triangles.foreach_get("vertices", T)
        shapes |= {f"P|{o.name}": P.reshape(-1, 3), f"T|{o.name}": T.reshape(-1, 3), f"M|{o.name}": np.array(thing[o.name])}
    np.savez_compressed(out / f"things{tag}.npz", **shapes)
    (out / f"clip{tag}.json").write_text(json.dumps({
        "format": "hgpt.recorded_clip/1", "source_file": Path(src).name, "source_sha256": hashlib.sha256(Path(src).read_bytes()).hexdigest(), "blender": bpy.app.version_string,
        "fps": sc.render.fps / sc.render.fps_base, "frames": frames, "armature": arm.name, "action": action if part == 1 else None,
        "bones": bones, "parents": [b.parent.name if b.parent else None for b in arm.data.bones], "meshes": rec, "rigid": [o.name for o in rigid],
        "privacy": "PRIVATE: contains model geometry; do not commit to a public repository"}, indent=1))
    print("recorded", len(frames), "frames,", len(soft), "bending and", len(rigid), "rigid meshes")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
