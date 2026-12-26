"""Extract a complete, portable *model package* from a rigged .blend (read-only).

    python3 extract_model_blender.py -- MODEL.blend OUT_DIR --name NAME
        [--body MESH] [--with A,B,C] [--roles body=X,garment=A,hair=B] [--as-shown A,B]

The package is what lets the engine evaluate deformation without Blender:

* ``package.json``  bones (rest matrices, parents, inherit flags, rotation modes),
  bone drivers and constraints, meshes (materials, modifiers, shading flags),
  shape-key names and driver definitions, the source file's SHA-256;
* ``package.npz``   vertices (Basis key), polygons, UVs, sparse skin weights,
  sparse shape-key deltas, the head sphere and rest measurements.

``--as-shown`` is for clothes whose cut or thickness comes from modifiers (Solidify, Displace, ...): the mesh is taken standing and with its modifiers, as Blender
shows it, together with the bone weights Blender gives the new points; the package says so.

The source file is opened and never saved. A package contains the model's
geometry: it is PRIVATE and must stay out of public repositories.
"""
import hashlib
import json
import os
import sys

import bpy
import numpy as np

FORMAT = "hgpt.model_package/1"


def arg(args, flag, default=None):
    return args[args.index(flag) + 1] if flag in args else default


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def driver_record(fc):
    d = fc.driver
    return {
        "data_path": fc.data_path, "array_index": fc.array_index, "type": d.type, "expression": d.expression,
        "variables": [{"name": v.name, "type": v.type,
                       "targets": [{"object": t.id.name if t.id else None, "bone": t.bone_target,
                                    "transform_type": t.transform_type, "transform_space": t.transform_space,
                                    "rotation_mode": t.rotation_mode, "data_path": t.data_path}
                                   for t in v.targets]} for v in d.variables],
        "keyframes": [[k.co[0], k.co[1]] for k in fc.keyframe_points],
        "modifiers": [m.type for m in fc.modifiers],
    }


def simple_props(x, skip=("rna_type", "bl_rna")):
    out = {}
    for k in dir(x):
        if k.startswith("_") or k in skip:
            continue
        try:
            v = getattr(x, k)
        except Exception:
            continue
        if isinstance(v, (int, float, bool, str)):
            out[k] = v
    return out


def as_shown(ob):
    """The mesh of an object without shape keys after its modifiers, armature at rest, masks off; new points bring their bone weights along."""
    masks = [m for m in ob.modifiers if m.type == "MASK" and m.show_viewport]
    for m in masks:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    for m in masks:
        m.show_viewport = True
    return me


def mesh_record(ob, idx, arrays, Winv, armature, shown=False):
    me = as_shown(ob) if shown else ob.data
    n = len(me.vertices)
    co = np.empty(n * 3)
    keys = me.shape_keys
    if keys:
        keys.key_blocks[0].data.foreach_get("co", co)
    else:
        me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    M = Winv @ np.array(ob.matrix_world)
    basis_co = co.copy()
    co = co @ M[:3, :3].T + M[:3, 3]
    p = f"m{idx}_"
    arrays[p + "co"] = co
    npoly = len(me.polygons)
    ls = np.empty(npoly, np.int32)
    lt = np.empty(npoly, np.int32)
    me.polygons.foreach_get("loop_start", ls)
    me.polygons.foreach_get("loop_total", lt)
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    sm = np.array([q.use_smooth for q in me.polygons], bool)
    mi = np.empty(npoly, np.int32)
    me.polygons.foreach_get("material_index", mi)
    arrays[p + "loop_v"], arrays[p + "poly_start"], arrays[p + "poly_total"] = lv, ls, lt
    arrays[p + "poly_smooth"], arrays[p + "poly_mat"] = sm, mi.astype(np.int16)
    uv = None
    if me.uv_layers:
        lay = me.uv_layers.active or me.uv_layers[0]
        uv = np.empty(len(me.loops) * 2, np.float32)
        lay.data.foreach_get("uv", uv)
        arrays[p + "uv"] = uv.reshape(-1, 2)
    if me.has_custom_normals:
        cn = np.empty(len(me.loops) * 3, np.float32)
        me.corner_normals.foreach_get("vector", cn)
        arrays[p + "corner_normals"] = cn.reshape(-1, 3)
    gnames = [g.name for g in ob.vertex_groups]
    start, gi, gw = [0], [], []
    for v in me.vertices:
        for g in v.groups:
            if g.weight > 0:
                gi.append(g.group)
                gw.append(g.weight)
        start.append(len(gi))
    arrays[p + "w_start"] = np.array(start, np.int32)
    arrays[p + "w_group"] = np.array(gi, np.int16)
    arrays[p + "w_val"] = np.array(gw, np.float64)
    rec = {"index": idx, "name": ob.name, "vertices": n, "polygons": npoly,
           "vertex_groups": gnames,
           "smooth_polygons": int(sm.sum()),
           "custom_normals": bool(me.has_custom_normals),
           "object_matrix_identity": bool(np.allclose(np.array(ob.matrix_world), np.eye(4), atol=1e-6)),
           "modifiers": [{"type": m.type, "name": m.name, "show_viewport": m.show_viewport,
                          "show_render": m.show_render,
                          "object": getattr(getattr(m, "object", None), "name", None),
                          "settings": simple_props(m)} for m in ob.modifiers],
           "materials": [], "shape_keys": None, "uv": uv is not None}
    if shown:
        rec["as_shown"] = {"what": "taken standing with its modifiers, as Blender shows it", "modifiers": [m.name for m in ob.modifiers if m.type not in ("ARMATURE", "MASK")], "vertices_before": len(ob.data.vertices)}
    for m in me.materials:
        mr = {"name": m.name if m else None}
        if m and m.use_nodes:
            for nd in m.node_tree.nodes:
                if nd.type == "BSDF_PRINCIPLED":
                    mr["base_color"] = [float(x) for x in nd.inputs["Base Color"].default_value]
                    mr["roughness"] = float(nd.inputs["Roughness"].default_value)
                    mr["metallic"] = float(nd.inputs["Metallic"].default_value)
                if nd.type == "TEX_IMAGE" and nd.image:
                    mr.setdefault("images", []).append(nd.image.name)
        rec["materials"].append(mr)
    if keys:
        ks = {"relative": keys.use_relative, "blocks": [], "drivers": [],
              "action": keys.animation_data.action.name if keys.animation_data and keys.animation_data.action else None}
        for j, kb in enumerate(keys.key_blocks):
            r = {"name": kb.name, "value": kb.value, "mute": kb.mute, "min": kb.slider_min, "max": kb.slider_max,
                 "vertex_group": kb.vertex_group, "relative_key": kb.relative_key.name}
            if j > 0:
                kc = np.empty(n * 3)
                kb.data.foreach_get("co", kc)
                rel = np.empty(n * 3)
                kb.relative_key.data.foreach_get("co", rel)
                d = (kc - rel).reshape(-1, 3) @ M[:3, :3].T
                nz = np.where(np.abs(d).max(axis=1) > 1e-9)[0]
                arrays[f"{p}k{j}_i"] = nz.astype(np.int32)
                arrays[f"{p}k{j}_d"] = d[nz]
                r["moved_vertices"] = int(len(nz))
            ks["blocks"].append(r)
        if keys.animation_data:
            ks["drivers"] = [driver_record(fc) for fc in keys.animation_data.drivers]
        rec["shape_keys"] = ks
    return rec, basis_co


def main(argv):
    args = argv[argv.index("--") + 1:]
    src, out = args[0], args[1]
    name = arg(args, "--name", os.path.splitext(os.path.basename(src))[0])
    os.makedirs(out, exist_ok=True)
    sha = sha256(src)
    bpy.ops.wm.open_mainfile(filepath=src)
    body_name = arg(args, "--body")
    if body_name:
        body = bpy.data.objects[body_name]
        arm = body.find_armature()
    else:
        arm = [o for o in bpy.data.objects if o.type == "ARMATURE"][0]
        body = max((o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm),
                   key=lambda o: len(o.data.vertices))
    extra = [bpy.data.objects[x] for x in (arg(args, "--with") or "").split(",") if x]
    roles = dict(x.split("=") for x in (arg(args, "--roles") or "").split(",") if "=" in x)
    shown = [x for x in (arg(args, "--as-shown") or "").split(",") if x]
    if [x for x in shown if bpy.data.objects[x].data.shape_keys]:
        raise SystemExit("--as-shown is for meshes without shape keys")
    if shown:
        arm.data.pose_position = "REST"                           # in memory only, the file is never saved
        bpy.context.view_layer.update()
    W = np.array(arm.matrix_world)
    Winv = np.linalg.inv(W)
    # rest measurements must not see a pose or an action
    bones = []
    for b in arm.data.bones:
        pb = arm.pose.bones[b.name]
        bones.append({
            "name": b.name, "parent": b.parent.name if b.parent else None, "deform": b.use_deform,
            "length": b.length, "matrix_local": [list(r) for r in b.matrix_local],
            "inherit_rotation": b.use_inherit_rotation, "inherit_scale": b.inherit_scale,
            "use_local_location": b.use_local_location, "use_connect": b.use_connect,
            "rotation_mode": pb.rotation_mode,
            "constraints": [{"type": c.type, "name": c.name, "target": getattr(getattr(c, "target", None), "name", None),
                             "subtarget": getattr(c, "subtarget", None), "settings": simple_props(c)}
                            for c in pb.constraints]})
    drivers = [driver_record(fc) for fc in (arm.animation_data.drivers if arm.animation_data else [])]
    arrays, meshes = {}, []
    for i, ob in enumerate([body] + extra):
        rec, _ = mesh_record(ob, i, arrays, Winv, arm, ob.name in shown)
        rec["role"] = roles.get(ob.name, "body" if i == 0 else "garment")
        meshes.append(rec)
    pkg = {
        "format": FORMAT, "name": name, "source_file": os.path.basename(src), "source_sha256": sha,
        "blender": bpy.app.version_string, "armature": arm.name,
        "armature_matrix_identity": bool(np.allclose(W, np.eye(4), atol=1e-6)),
        "armature_action": arm.animation_data.action.name if arm.animation_data and arm.animation_data.action else None,
        "bones": bones, "bone_drivers": drivers, "meshes": meshes,
        "privacy": "PRIVATE: contains model geometry; do not commit to a public repository",
    }
    np.savez(os.path.join(out, "package.npz"), **arrays)
    json.dump(pkg, open(os.path.join(out, "package.json"), "w"), indent=1)
    print(json.dumps({"package": out, "meshes": [(m["name"], m["vertices"], m["role"]) for m in meshes],
                      "bones": len(bones), "bone_drivers": len(drivers), "sha256": sha}))


if __name__ == "__main__":
    main(sys.argv)
