"""Dump Blender's own evaluation of a motion: every mesh vertex, every bone, every shape key.

    python3 blender_reference.py -- SOURCE.blend MOTION.json OUT_DIR
        [--body MESH] [--with A,B] [--frames 0,10,20 | --step N]
        [--keep-helper-modes | --all-quaternion]  [--no-verts]

This is the independent reference for the portable evaluator (``hgpt_engine/deform.py``)
and for the runtime checks: ``OUT_DIR/verts_<mesh>.npy`` (frames, vertices, 3) float32,
``OUT_DIR/bones.npy`` (frames, bones, 4, 4) and ``OUT_DIR/reference.json``.

``--all-quaternion`` repeats the v0.2 bake (every bone forced to quaternion mode, which
disables Euler rotation drivers); the default leaves helper bones in their authored mode.
The source file is never saved.
"""
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Quaternion, Vector


def arg(args, flag, default=None):
    return args[args.index(flag) + 1] if flag in args else default


def helper_bones(arm):
    """Bones the rig itself moves (drivers, constraints)."""
    out = set()
    if arm.animation_data:
        for d in arm.animation_data.drivers:
            if d.data_path.startswith("pose.bones"):
                out.add(d.data_path.split('"')[1])
    out |= {pb.name for pb in arm.pose.bones if pb.constraints}
    return out


def clear_foreign_actions(body_meshes, arm, keep_keys=False):
    """Detach animation authored for another motion (copy in memory only)."""
    muted = []
    if arm.animation_data and arm.animation_data.action:
        muted.append(arm.animation_data.action.name)
        arm.animation_data.action = None
    for ob in body_meshes:
        sk = ob.data.shape_keys
        if sk and sk.animation_data and sk.animation_data.action and not keep_keys:
            muted.append(sk.animation_data.action.name)
            sk.animation_data.action = None
            for kb in sk.key_blocks[1:]:
                kb.value = 0.0
    return muted


def apply_motion_frame(arm, frame, helpers, all_quaternion=False):
    for pb in arm.pose.bones:
        if pb.name in helpers and pb.name not in frame["rot"] and not all_quaternion:
            continue
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion(frame["rot"].get(pb.name, (1, 0, 0, 0)))
        pb.location = Vector(frame.get("loc", {}).get(pb.name, (0, 0, 0)))
        pb.scale = (1, 1, 1)


def evaluated_vertices(ob, Winv):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    M = Winv @ np.array(ob.matrix_world)
    ev.to_mesh_clear()
    return co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]


def main(argv):
    args = argv[argv.index("--") + 1:]
    src, motion_path, out = args[:3]
    os.makedirs(out, exist_ok=True)
    motion = json.load(open(motion_path))
    bpy.ops.wm.open_mainfile(filepath=src)
    body_name = arg(args, "--body")
    if body_name:
        body = bpy.data.objects[body_name]
        arm = body.find_armature()
    else:
        arm = [o for o in bpy.data.objects if o.type == "ARMATURE"][0]
        body = max((o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm),
                   key=lambda o: len(o.data.vertices))
    meshes = [body] + [bpy.data.objects[x] for x in (arg(args, "--with") or "").split(",") if x]
    muted = clear_foreign_actions(meshes, arm)
    helpers = helper_bones(arm)
    allq = "--all-quaternion" in args
    if "--frames" in args:
        frames = [int(x) for x in arg(args, "--frames").split(",")]
    else:
        frames = list(range(0, motion["frame_count"], int(arg(args, "--step", 1))))
    Winv = np.linalg.inv(np.array(arm.matrix_world))
    names = [pb.name for pb in arm.pose.bones]
    bones = np.zeros((len(frames), len(names), 4, 4))
    stacks = {ob.name: None for ob in meshes}
    keyvals = {ob.name: [] for ob in meshes}
    for i, f in enumerate(frames):
        apply_motion_frame(arm, motion["frames"][f], helpers, allq)
        bpy.context.view_layer.update()
        bones[i] = [np.array(pb.matrix) for pb in arm.pose.bones]
        for ob in meshes:
            dg = bpy.context.evaluated_depsgraph_get()
            sk = ob.data.shape_keys
            if sk:
                ek = sk.evaluated_get(dg)
                keyvals[ob.name].append({k.name: k.value for k in ek.key_blocks[1:]})
            if "--no-verts" not in args:
                co = evaluated_vertices(ob, Winv)
                if stacks[ob.name] is None:
                    stacks[ob.name] = np.zeros((len(frames), len(co), 3), np.float32)
                stacks[ob.name][i] = co
    np.save(os.path.join(out, "bones.npy"), bones)
    files = {}
    for ob in meshes:
        if stacks[ob.name] is not None:
            fn = f"verts_{ob.name}.npy"
            np.save(os.path.join(out, fn), stacks[ob.name])
            files[ob.name] = fn
    json.dump({"format": "hgpt.blender_reference/1", "source": os.path.basename(src), "motion": motion["exercise"],
               "frames": frames, "bones": names, "meshes": files, "key_values": keyvals, "helper_bones": sorted(helpers),
               "foreign_actions_muted": muted, "all_quaternion": allq,
               "rotation_modes": {pb.name: pb.rotation_mode for pb in arm.pose.bones if pb.name in helpers}},
              open(os.path.join(out, "reference.json"), "w"))
    print(json.dumps({"frames": len(frames), "meshes": {k: (0 if v is None else v.shape[1]) for k, v in stacks.items()},
                      "helpers": sorted(helpers), "muted": muted}))


if __name__ == "__main__":
    main(sys.argv)
