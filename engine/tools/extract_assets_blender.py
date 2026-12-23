"""Pictures and equipment meshes of a Blender file as plain files (opens the file read-only, never saves it; needs bpy).

    python3 tools/extract_assets_blender.py MODEL.blend OUT_DIR [--equipment OBJECT] [--long-axis x|y|z] [--flat-axis x|y|z] [--images NAME,NAME] [--size 2048]

OUT_DIR/textures/<image>.jpg   colour pictures, reduced to --size
OUT_DIR/equipment.npz          the equipment mesh by material, in the engine's frame: z along the handle, y through the flat sides, origin
                               in the middle; plus each material's colour, roughness and metalness
Private data: never committed.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import numpy as np

AX = {"x": 0, "y": 1, "z": 2}


def main(a):
    import bpy
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    out = Path(a[1])
    (out / "textures").mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=a[0], load_ui=False)
    size = int(opt.get("size", 2048))
    if opt.get("images"):
        from PIL import Image
        for n in opt["images"].split(","):
            im = bpy.data.images[n]
            p = Image.open(io.BytesIO(bytes(im.packed_file.data))).convert("RGB")
            if max(p.size) > size:
                p = p.resize((size, size), Image.LANCZOS)
            f = out / "textures" / (n.replace("/", "_") + ".jpg")
            p.save(f, quality=90)
            print(n, "->", f.name, p.size, f.stat().st_size)
    if opt.get("equipment"):
        me = bpy.data.objects[opt["equipment"]].data
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(float)
        me.calc_loop_triangles()
        t = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", t)
        k = np.empty(len(me.loop_triangles), np.int32)
        me.loop_triangles.foreach_get("material_index", k)
        nor = np.empty(len(me.corner_normals) * 3, np.float32)
        me.corner_normals.foreach_get("vector", nor)
        lt = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("loops", lt)
        s, f = AX[opt.get("long-axis", "x")], AX[opt.get("flat-axis", "y")]
        third = 3 - s - f
        M = np.zeros((3, 3))
        M[2, s] = M[1, f] = M[0, third] = 1
        if np.linalg.det(M) < 0:
            M[0] *= -1
        mid = 0.5 * (co.min(0) + co.max(0))
        z, mats = {}, []
        for i, m in enumerate(me.materials):
            b = next(q for q in m.node_tree.nodes if q.type == "BSDF_PRINCIPLED")
            tr, lo = t.reshape(-1, 3)[k == i], lt.reshape(-1, 3)[k == i]
            key = np.column_stack([tr.ravel(), np.round(nor.reshape(-1, 3)[lo.ravel()] * 4096).astype(np.int64)])
            _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
            z[f"m{i}_P"] = ((co[tr.ravel()[first]] - mid) @ M.T).astype(np.float32)
            z[f"m{i}_N"] = (nor.reshape(-1, 3)[lo.ravel()[first]] @ M.T).astype(np.float32)
            z[f"m{i}_T"] = inv.reshape(-1, 3).astype(np.int32)
            mats.append({"name": m.name, "colour": list(b.inputs["Base Color"].default_value)[:3], "roughness": b.inputs["Roughness"].default_value, "metallic": b.inputs["Metallic"].default_value})
            print(m.name, "triangles", len(tr), "vertices", len(first))
        np.savez_compressed(out / "equipment.npz", materials=json.dumps(mats), **z)
        e = (co.max(0) - co.min(0)) @ np.abs(M).T * 1000
        print("equipment %.1f x %.1f x %.1f mm (across corners, across flats, along the handle)" % tuple(e))


if __name__ == "__main__":
    main(sys.argv[1:])
