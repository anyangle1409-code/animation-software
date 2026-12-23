"""Bake an engine motion onto a COPY of a model, check the mesh every frame, export GLB.

    python3 bake_motion_blender.py -- SOURCE.blend MOTION.json OUT_DIR --name NAME
        [--expect-sha SHA256] [--profile PROFILE.json] [--step N] [--no-glb]

* The source file is opened read-only and verified by SHA-256 (if given); the
  baked result is saved as OUT_DIR/NAME.blend (refuses to overwrite).
* Keys pose-bone rotation (quaternion) and location for every frame, adds
  rigid dumbbells from the motion's equipment track.
* Skeleton fidelity: Blender pose matrices vs the engine's own FK.
* Mesh checks on the evaluated body (armature + driven correctives): face
  self-intersections (adjacent faces excluded), edge strain, dumbbell
  penetration, corrective-key activity, and an ablation at the worst frame
  (correctives muted) to attribute intersections to skinning vs shape keys.
* Exports OUT_DIR/NAME.glb and measures GLB-vs-Blender vertex error per frame
  after re-importing it into an empty scene.
Writes OUT_DIR/NAME_mesh_report.json and OUT_DIR/NAME_export_report.json.
"""
import hashlib
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hgpt_engine.exercise import poses_from_motion  # noqa: E402
from hgpt_engine.skeleton import Skeleton  # noqa: E402


def arg(args, flag, default=None, cast=str):
    return cast(args[args.index(flag) + 1]) if flag in args else default


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def evaluated_coords(obj, depsgraph):
    ev = obj.evaluated_get(depsgraph)
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    M = np.array(obj.matrix_world)
    co = co @ M[:3, :3].T + M[:3, 3]
    polys = [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return co, polys


def self_intersections(co, polys, region_mask=None):
    """Intersecting face pairs that share no vertex (optionally limited to a vertex region)."""
    use = polys
    if region_mask is not None:
        use = [p for p in polys if region_mask[list(p)].any()]
    if not use:
        return 0, []
    tree = BVHTree.FromPolygons([Vector(v) for v in co], use, all_triangles=False, epsilon=0.0)
    pairs = tree.overlap(tree)
    bad = []
    for i, j in pairs:
        if i >= j or set(use[i]) & set(use[j]):
            continue
        bad.append((i, j))
    centres = [np.mean(co[list(use[i])], axis=0).tolist() for i, _ in bad[:20]]
    return len(bad), centres


def main(argv):
    args = argv[argv.index("--") + 1:]
    src, motion_path, out_dir = args[0], args[1], args[2]
    name = arg(args, "--name")
    step = arg(args, "--step", 1, int)
    expect = arg(args, "--expect-sha")
    profile = arg(args, "--profile")
    os.makedirs(out_dir, exist_ok=True)
    out_blend = os.path.join(out_dir, name + ".blend")
    if os.path.exists(out_blend):
        raise SystemExit(f"refusing to overwrite {out_blend}")
    src_sha = sha256(src)
    if expect and src_sha != expect:
        raise SystemExit(f"source SHA-256 {src_sha} != expected {expect}")
    motion = json.load(open(motion_path))

    bpy.ops.wm.open_mainfile(filepath=src)
    scene = bpy.context.scene
    body_name = arg(args, "--body")
    if body_name:
        body = bpy.data.objects[body_name]
        arm = body.find_armature()
    else:
        arm = [o for o in bpy.data.objects if o.type == "ARMATURE"][0]
        body = max((o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm),
                   key=lambda o: len(o.data.vertices))
    # A keyed shape-key action in the source was authored for another animation's timing: its correctives
    # would fire at the wrong moments of this motion. Mute it in the baked copy (reported; source untouched).
    foreign_action = None
    skd = body.data.shape_keys
    if skd and skd.animation_data and skd.animation_data.action and "--keep-shape-key-action" not in args:
        foreign_action = skd.animation_data.action.name
        skd.animation_data.action = None
        for kb in skd.key_blocks[1:]:
            kb.value = 0.0
    # skinned garments / hair that should travel with the body into the export (--with A,B)
    extra = [bpy.data.objects[x] for x in (arg(args, "--with") or "").split(",") if x]
    n = motion["frame_count"]
    scene.render.fps = motion["fps"]
    scene.frame_start, scene.frame_end = 0, n - 1

    # ---- key the motion -------------------------------------------------------
    arm.animation_data_create()
    act = bpy.data.actions.new(f"{motion['exercise']}__{name}")
    arm.animation_data.action = act
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    for f, fr in enumerate(motion["frames"]):
        for pb in arm.pose.bones:
            q = fr["rot"].get(pb.name, [1, 0, 0, 0])
            t = fr.get("loc", {}).get(pb.name, [0, 0, 0])
            pb.rotation_quaternion = Quaternion(q)
            pb.location = Vector(t)
            if pb.name in fr["rot"] or f == 0:
                pb.keyframe_insert("rotation_quaternion", frame=f)
            if pb.name in fr.get("loc", {}) or f == 0:
                pb.keyframe_insert("location", frame=f)
    for fc in _fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"

    # ---- dumbbells --------------------------------------------------------------
    dbs = {}
    for side, eq in motion.get("equipment", {}).items():
        d = eq["definition"]
        ob = _make_dumbbell(f"HGPT_Dumbbell_{side}", d)
        for f, fr in enumerate(eq["frames"]):
            c, ax = Vector(fr["centre"]), Vector(fr["axis"]).normalized()
            rot = Vector((0, 0, 1)).rotation_difference(ax).to_matrix().to_4x4()
            ob.matrix_world = Matrix.Translation(c) @ rot
            ob.keyframe_insert("location", frame=f)
            ob.keyframe_insert("rotation_euler", frame=f)
        dbs[side] = (ob, d)

    # ---- skeleton fidelity (Blender pose vs engine FK) ----------------------------
    skel_rep = {}
    if profile:
        sk = Skeleton.from_profile(profile)
        poses = poses_from_motion(sk, motion)
        driven = sorted({d.data_path.split('"')[1] for d in (arm.animation_data.drivers if arm.animation_data else [])
                         if d.data_path.startswith("pose.bones")})
        driven += [pb.name for pb in arm.pose.bones if pb.constraints and pb.name not in driven]
        worst_mm, worst_deg = 0.0, 0.0
        for f in range(0, n, step):
            scene.frame_set(f)
            for pb in arm.pose.bones:
                if pb.name in driven:
                    continue
                Pb = np.array(pb.matrix)
                Pe = poses[f][pb.name]
                worst_mm = max(worst_mm, float(np.linalg.norm(Pb[:3, 3] - Pe[:3, 3])) * 1000)
                R = Pb[:3, :3] @ Pe[:3, :3].T
                worst_deg = max(worst_deg, math.degrees(math.acos(max(-1, min(1, (np.trace(R) - 1) / 2)))))
        skel_rep = {"blender_vs_engine_head_mm": worst_mm, "blender_vs_engine_rot_deg": worst_deg,
                    "excluded_rig_driven_bones": driven,
                    "note": "bones moved by the model's own drivers/constraints are not engine-controlled"}

    # ---- mesh checks ----------------------------------------------------------------
    dg = bpy.context.evaluated_depsgraph_get()
    scene.frame_set(0)
    rest_co, polys = evaluated_coords(body, dg)
    me = body.data
    if len(rest_co) != len(me.vertices):
        raise SystemExit(f"{body.name}: modifiers change the vertex count ({len(me.vertices)} -> {len(rest_co)}); "
                         "pass --body with the export-ready skinned mesh")
    edges = np.array([e.vertices[:] for e in me.edges])
    base_co = np.array([v.co for v in me.vertices])
    base_len = np.linalg.norm(base_co[edges[:, 0]] - base_co[edges[:, 1]], axis=1)
    groups = {vg.index: vg.name for vg in body.vertex_groups}
    wmax = {}
    for v in me.vertices:
        best = max(v.groups, key=lambda g: g.weight, default=None)
        wmax[v.index] = groups.get(best.group, "") if best else ""
    region = {
        "shoulder_axilla": np.array([any(k in wmax[i] for k in ("clavicle", "scapula", "upperarm", "scap_glide"))
                                     for i in range(len(me.vertices))]),
        "hands": np.array([any(k in wmax[i] for k in ("hand", "thumb", "index", "middle", "ring", "pinky", "metacarpal"))
                           for i in range(len(me.vertices))]),
    }
    keys = me.shape_keys.key_blocks if me.shape_keys else []
    frames = []
    for f in range(0, n, step):
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        co, _ = evaluated_coords(body, dg)
        L = np.linalg.norm(co[edges[:, 0]] - co[edges[:, 1]], axis=1)
        strain = L / np.maximum(base_len, 1e-9)
        sh = region["shoulder_axilla"][edges[:, 0]]
        n_si_sh, c_sh = self_intersections(co, polys, region["shoulder_axilla"])
        n_si_hand, _ = self_intersections(co, polys, region["hands"])
        pen = {}
        for side, (ob, d) in dbs.items():
            Mi = np.linalg.inv(np.array(ob.matrix_world))
            loc = co @ Mi[:3, :3].T + Mi[:3, 3]
            r = np.hypot(loc[:, 0], loc[:, 1])
            z = np.abs(loc[:, 2])
            half_bar = d["handle_length"] / 2
            in_plate = (r < d["plate_radius"]) & (z > half_bar) & (z < half_bar + d["plate_width"])
            in_handle = (r < d["handle_radius"] - 0.004) & (z <= half_bar)
            pen[side] = {"plate_verts": int((in_plate & ~region["hands"]).sum()),
                         "plate_verts_hand": int((in_plate & region["hands"]).sum()),
                         "handle_deep_verts": int(in_handle.sum())}
        frames.append({"frame": f, "self_intersections_shoulder": n_si_sh, "self_intersections_hands": n_si_hand,
                       "shoulder_intersection_centres": c_sh[:5],
                       "strain_shoulder_max": float(strain[sh].max()), "strain_shoulder_min": float(strain[sh].min()),
                       "strain_shoulder_p999": float(np.percentile(strain[sh], 99.9)),
                       "strain_shoulder_p001": float(np.percentile(strain[sh], 0.1)),
                       "strain_over_1_6": int((strain > 1.6).sum()), "strain_under_0_5": int((strain < 0.5).sum()),
                       "dumbbell": pen,
                       "correctives": {k.name: round(k.value, 3) for k in keys[1:] if k.value > 1e-3}})
    worst = max(frames, key=lambda r: r["self_intersections_shoulder"])
    # ablation at the worst frame: correctives muted
    scene.frame_set(worst["frame"])
    saved = [(k, k.mute) for k in keys[1:]]
    for k, _ in saved:
        k.mute = True
    dg = bpy.context.evaluated_depsgraph_get()
    co, _ = evaluated_coords(body, dg)
    abl, _ = self_intersections(co, polys, region["shoulder_axilla"])
    for k, m in saved:
        k.mute = m
    summ = {"ok": 0, "warn": 0, "fail": 0}
    rows = []

    def row(check, value, warn, fail, detail=""):
        lvl = "fail" if value > fail else ("warn" if value > warn else "ok")
        summ[lvl] += 1
        rows.append({"check": check, "level": lvl, "value": value, "bound": {"warn": warn, "fail": fail}, "detail": detail})

    row("mesh.self_intersections_shoulder_max", max(r["self_intersections_shoulder"] for r in frames), 0, 20,
        f"worst frame {worst['frame']}; with correctives muted there: {abl}")
    row("mesh.self_intersections_hands_max", max(r["self_intersections_hands"] for r in frames), 60, 200,
        "grip: finger-palm contact produces some")
    row("mesh.edge_strain_shoulder_p99_9", max(r["strain_shoulder_p999"] for r in frames), 1.6, 2.2,
        f"99.9th percentile of edge length / rest; single worst edge {max(r['strain_shoulder_max'] for r in frames):.2f}")
    row("mesh.edge_compression_shoulder_p0_1", 1 / max(min(r["strain_shoulder_p001"] for r in frames), 1e-6), 2.0, 4.0,
        f"rest / 0.1th percentile edge length; single worst {1 / max(min(r['strain_shoulder_min'] for r in frames), 1e-6):.2f}")
    for side in dbs:
        row(f"equipment.dumbbell_plate_body_verts_{side}", max(r["dumbbell"][side]["plate_verts"] for r in frames), 0, 10)
        row(f"equipment.dumbbell_handle_deep_verts_{side}", max(r["dumbbell"][side]["handle_deep_verts"] for r in frames), 5, 40,
            "vertices more than 4 mm inside the handle")
    mesh_rep = {"format": "hgpt.mesh_verification/1", "source_sha256": src_sha, "model": body.name,
                "frames_checked": len(frames), "step": step, "summary": summ, "rows": rows,
                "ablation": {"frame": worst["frame"], "with_correctives": worst["self_intersections_shoulder"],
                             "correctives_muted": abl},
                "skeleton_fidelity": skel_rep, "frames": frames}

    bpy.ops.wm.save_as_mainfile(filepath=out_blend, copy=True)
    out_sha = sha256(out_blend)
    os.chmod(out_blend, 0o444)
    mesh_rep["baked_blend"] = {"file": os.path.basename(out_blend), "sha256": out_sha}
    json.dump(mesh_rep, open(os.path.join(out_dir, name + "_mesh_report.json"), "w"), indent=1)
    print(json.dumps({"mesh": summ, "skeleton": skel_rep, "ablation": mesh_rep["ablation"], "foreign_shape_key_action_muted": foreign_action}))

    if "--no-glb" in args:
        return
    # ---- GLB export + fidelity ------------------------------------------------------
    glb = os.path.join(out_dir, name + ".glb")
    if os.path.exists(glb):
        raise SystemExit(f"refusing to overwrite {glb}")
    # driver-controlled correctives do not travel in glTF: bake their values to keyframes (copy only)
    baked_keys = []
    sk_data = me.shape_keys
    if sk_data and sk_data.animation_data and sk_data.animation_data.drivers:
        vals = {}
        for f in range(n):
            scene.frame_set(f)
            for k in keys[1:]:
                vals.setdefault(k.name, []).append(k.value)
        for drv in list(sk_data.animation_data.drivers):
            sk_data.animation_data.drivers.remove(drv)
        for name_k, series in vals.items():
            kb = keys[name_k]
            for f, v in enumerate(series):
                kb.value = v
                kb.keyframe_insert("value", frame=f)
            baked_keys.append(name_k)
    bpy.ops.object.select_all(action="DESELECT")
    for ob in [arm, body] + extra + [o for o, _ in dbs.values()]:
        ob.hide_set(False)
        ob.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_animations=True,
                              export_frame_range=True, export_force_sampling=True, export_morph=True,
                              export_morph_animation=True, export_skins=True, export_def_bones=False,
                              export_animation_mode="SCENE", export_yup=True, export_apply=False)
    ref = {}
    in_face = np.zeros(len(body.data.vertices), bool)          # glTF drops loose (face-less) vertices
    for p in body.data.polygons:
        in_face[list(p.vertices)] = True
    loose = int((~in_face).sum())
    sample = list(range(0, n, max(1, n // 16))) + [n - 1]
    for f in sample:
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        ref[f] = evaluated_coords(body, dg)[0][in_face]
        for side, (ob, _) in dbs.items():
            ref[(f, side)] = np.array(ob.matrix_world)[:3, 3].copy()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = motion["fps"]               # the importer converts glTF seconds with this
    bpy.ops.import_scene.gltf(filepath=glb)
    owners = list(sc.objects) + [o.data.shape_keys for o in sc.objects if o.type == "MESH" and o.data.shape_keys]
    for ob in owners:                           # make each imported animation (incl. morph weights) active
        ad = ob.animation_data
        if ad and ad.action is None and ad.nla_tracks:
            for tr in ad.nla_tracks:
                if tr.strips:
                    ad.action = tr.strips[0].action
                    tr.mute = True
                    break
    meshes = [o for o in sc.objects if o.type == "MESH"]
    ibody = max(meshes, key=lambda o: len(o.data.vertices))
    import_frame_offset = 0
    errs = []
    for f in sample:
        sc.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        co, _ = evaluated_coords(ibody, dg)
        kd = KDTree(len(co))
        for i, v in enumerate(co):
            kd.insert(Vector(v), i)
        kd.balance()
        d = np.array([kd.find(Vector(v))[2] for v in ref[f][::7]])
        errs.append({"frame": f, "max_mm": float(d.max() * 1000), "p95_mm": float(np.percentile(d, 95) * 1000)})
    summ = {"ok": 0, "warn": 0, "fail": 0}
    worst_e = max(e["max_mm"] for e in errs)
    lvl = "fail" if worst_e > 5 else ("warn" if worst_e > 1 else "ok")
    summ[lvl] += 1
    exp_rep = {"format": "hgpt.export_fidelity/1", "glb": os.path.basename(glb), "glb_sha256": sha256(glb),
               "baked_driver_shape_keys": baked_keys, "loose_vertices_excluded": loose,
               "foreign_shape_key_action_muted": foreign_action,
               "glb_bytes": os.path.getsize(glb), "summary": summ,
               "rows": [{"check": "export.glb_vs_blender_vertex_mm_max", "level": lvl, "value": worst_e,
                         "bound": {"warn": 1, "fail": 5},
                         "detail": "every 7th body vertex: distance to nearest re-imported GLB vertex, sampled frames"}],
               "frames": errs}
    json.dump(exp_rep, open(os.path.join(out_dir, name + "_export_report.json"), "w"), indent=1)
    print(json.dumps({"export": summ, "worst_mm": worst_e, "glb_bytes": exp_rep["glb_bytes"]}))


def _fcurves(act):
    if hasattr(act, "fcurves") and len(getattr(act, "fcurves", [])):
        return list(act.fcurves)
    out = []
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                out += list(bag.fcurves)
    return out


def _make_dumbbell(name, d):
    import bmesh
    bm = bmesh.new()
    half = d["handle_length"] / 2
    bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=d["handle_radius"], radius2=d["handle_radius"],
                          depth=d["handle_length"] + 2 * d["plate_width"])
    for sgn in (1, -1):
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=d["plate_radius"],
                                    radius2=d["plate_radius"], depth=d["plate_width"])
        bmesh.ops.translate(bm, verts=res["verts"], vec=(0, 0, sgn * (half + d["plate_width"] / 2)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.rotation_mode = "XYZ"
    return ob


if __name__ == "__main__":
    main(sys.argv)
