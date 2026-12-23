"""Extract an engine skeleton profile from a rigged .blend (read-only).

    python3 extract_profile_blender.py -- MODEL.blend OUT_profile.json [--stature 1.82] [--name NAME]

Opens the file, never saves it. Writes bone rest matrices, the anatomical
conventions found from the geometry (forward from the toes, which suffix is on
the anatomical right), the head-clearance sphere from the mesh, the file's
SHA-256, and estimated ISB landmarks (hgpt_engine.adapt).

The profile holds rig numbers only (no mesh vertices). Keep profiles of private
models out of public repositories all the same.
"""
import hashlib
import json
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hgpt_engine.adapt import place_landmarks  # noqa: E402
from hgpt_engine.skeleton import Skeleton  # noqa: E402


def main(argv):
    args = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    src, out = args[0], args[1]
    stature = float(args[args.index("--stature") + 1]) if "--stature" in args else None
    name = args[args.index("--name") + 1] if "--name" in args else os.path.splitext(os.path.basename(src))[0]
    sha = hashlib.sha256(open(src, "rb").read()).hexdigest()
    bpy.ops.wm.open_mainfile(filepath=src)
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise SystemExit(f"expected one armature, found {[a.name for a in arms]}")
    arm = arms[0]
    W = np.array(arm.matrix_world)
    if not np.allclose(W, np.eye(4), atol=1e-6):
        print("WARNING: armature object transform is not identity; profile is in armature space")
    bones = []
    for b in arm.data.bones:
        bones.append({"name": b.name, "parent": b.parent.name if b.parent else None,
                      "deform": b.use_deform, "length": b.length,
                      "matrix_local": [list(r) for r in b.matrix_local]})
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm]
    body = max(meshes, key=lambda o: len(o.data.vertices))
    co = np.array([v.co for v in body.data.vertices])
    Mb = np.linalg.inv(W) @ np.array(body.matrix_world)
    co = co @ Mb[:3, :3].T + Mb[:3, 3]
    height = float(co[:, 2].max() - co[:, 2].min())
    heads = {b["name"]: np.array(b["matrix_local"])[:3, 3] for b in bones}

    # forward: toes are anterior to ankles
    toe = [n for n in heads if n.startswith("toe")]
    foot = [n for n in heads if n.startswith("foot")]
    dy = np.mean([heads[t][1] for t in toe]) - np.mean([heads[f][1] for f in foot])
    forward = [0.0, 1.0 if dy > 0 else -1.0, 0.0]
    up = [0.0, 0.0, 1.0]
    right = np.cross(forward, up)
    lx = np.mean([heads[n] @ right for n in heads if n.endswith("_l")])
    rx = np.mean([heads[n] @ right for n in heads if n.endswith("_r")])
    right_suffix, left_suffix = ("_r", "_l") if rx > lx else ("_l", "_r")

    # head sphere: mesh points above the neck joint
    neck_z = heads["head"][2]
    hp = co[co[:, 2] > neck_z]
    hc = (hp.max(0) + hp.min(0)) / 2
    hr = float(np.max(np.linalg.norm(hp - hc, axis=1)) * 0.92)

    # posterior skin height field over the upper back (scapula contact surface):
    # for each 1 cm cell in (lateral, vertical) the most posterior skin point.
    mid_x = float(np.mean([heads["neck"][0], heads["pelvis"][0]]))
    gh_z = float(np.mean([heads[n][2] for n in heads if n.startswith("upperarm")]))
    gh_half = float(np.mean([abs(heads[n][0] - mid_x) for n in heads if n.startswith("upperarm")]))
    back_sign = -forward[1]                       # +1 when posterior is +Y
    dx = 0.01
    xs = np.arange(-gh_half * 1.05, gh_half * 1.05 + 1e-9, dx)
    zs = np.arange(gh_z - 0.26, gh_z + 0.04 + 1e-9, dx)
    torso = co[(np.abs(co[:, 0] - mid_x) < gh_half * 1.1) & (co[:, 2] > zs[0] - dx) & (co[:, 2] < zs[-1] + dx)]
    grid = np.full((len(zs), len(xs)), np.nan)
    for i, z in enumerate(zs):
        row = torso[np.abs(torso[:, 2] - z) < dx * 0.75]
        for j, x in enumerate(xs):
            cell = row[np.abs(row[:, 0] - mid_x - x) < dx * 0.75]
            if len(cell):
                grid[i, j] = float(np.max(cell[:, 1] * back_sign))
    for i in range(len(zs)):                      # fill holes along each row
        r = grid[i]
        ok = ~np.isnan(r)
        if ok.sum() >= 2:
            grid[i] = np.interp(xs, xs[ok], r[ok])
    back_surface = {"x0": float(xs[0] + mid_x), "z0": float(zs[0]), "d": dx, "nx": len(xs), "nz": len(zs),
                    "back_sign": back_sign, "posterior": np.nan_to_num(grid, nan=-9).round(5).tolist(),
                    "note": "most posterior skin coordinate (posterior axis, metres) per 1 cm cell of the rest mesh"}

    prof = {
        "name": name,
        "conventions": {"forward": forward, "up": up, "right_suffix": right_suffix, "left_suffix": left_suffix},
        "bones": bones,
        "meta": {"source_file": os.path.basename(src), "source_sha256": sha,
                 "blender": bpy.app.version_string, "armature": arm.name, "body_mesh": body.name,
                 "mesh_height_m": height, "head_sphere": {"centre": hc.tolist(), "radius": hr},
                 "back_surface": back_surface,
                 "side_label_note": ("bone suffix '_l' is on the ANATOMICAL RIGHT of this model"
                                     if right_suffix == "_l" else "bone suffixes match the anatomical sides")},
    }
    sk = Skeleton.from_profile(prof)
    place_landmarks(sk, stature or height, back_surface)
    d = sk.to_profile()
    d["meta"] = prof["meta"] | {"landmark_rules": sk.meta.get("landmark_rules")}
    with open(out, "w") as f:
        json.dump(d, f, indent=1)
    print(json.dumps({"out": out, "bones": len(bones), "height": height, "forward": forward,
                      "right_suffix": right_suffix, "sha256": sha}))


if __name__ == "__main__":
    main(sys.argv)
