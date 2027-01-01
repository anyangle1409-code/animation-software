"""Write the standing model of a case as one GLB file: body and clothes in the standing position, skeleton, weights, pictures; no movement.

    python3 tools/export_standing.py CASE.json OUT.glb [--textures MESH=picture.jpg,MESH=picture.jpg]

The surface is the model's own standing surface (no shape of any movement is mixed in), so the file can carry every exercise.
Needs only Python and numpy. Private data: never committed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.case import Case                                        # noqa: E402
from hgpt_engine.export import SKIN, picture_of                          # noqa: E402
from hgpt_engine.gltf import Glb                                         # noqa: E402
from hgpt_engine.runtime import RuntimeMesh                              # noqa: E402


def standing_mesh(r):
    """The played mesh ``r`` without its movement shapes. Its base already is the standing surface."""
    return RuntimeMesh(r.name, r.role, r.base, r.tris, r.bones, r.weights, r.n0)


def export_standing(case, path, textures=None, name=None):
    st = case.stage
    if st.runtime is None:
        raise ValueError("build the played form first (tools/build_runtime.py)")
    G, rec = Glb(), []
    skin, ids = G.skeleton(st.pkg)
    G.j["asset"]["extras"] = {"title": name or f"{case.label}, standing", "version": case.version, "status": "DRAFT", "note": "standing model without movement; approval is recorded beside the file, not in it"}
    for r in st.runtime.meshes.values():
        m = st.pkg.mesh(r.name)
        off = float(np.linalg.norm(r.base - st.rest(m), axis=1).max())
        if off > 1e-6:
            raise ValueError(f"{r.name}: the played form does not start from the standing surface (off by {off * 1000:.3f} mm)")
        colour, rough = SKIN.get(r.role, SKIN["garment"])
        pic, uv = (textures or {}).get(r.name), None
        if pic and m.uv is not None:
            data, uv = picture_of(m, pic)
            mat = G.material(r.name, (1, 1, 1), rough, image=data, mime="image/png" if data[:4] == b"\x89PNG" else "image/jpeg")
        else:
            mat = G.material(r.name, colour, rough)
        rec.append(G.skinned_mesh(standing_mesh(r), skin, mat, st.visible_tris() if r.name == st.body.name else None, uv)[1])
    size = G.write(path)
    return {"format": "hgpt.standing/1", "title": case.label, "version": case.version, "status": "DRAFT", "bytes": size, "bones": len(ids), "meshes": rec}


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    tex = dict(q.split("=", 1) for q in opt["textures"].split(",")) if opt.get("textures") else None
    rec = export_standing(Case.load(a[0]), a[1], tex)
    Path(a[1]).with_suffix(".export.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
