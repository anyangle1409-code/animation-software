"""A finished case (skeleton, played meshes, dumbbells, motion) as one GLB file, with a record of what went where."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import meshops as mo
from .equipment_checks import equipment_pose
from .gltf import C, Glb, continuous, xyzw
from .reference_clip import refuse

SKIN = {"body": ((.72, .53, .42), .62), "garment": ((.035, .037, .042), .8), "footwear": ((.05, .05, .055), .6), "hair": ((.09, .055, .035), .62)}                 # hair shines like the skin: the hairline is painted on the scalp, and where both meet a different gloss would show as a line


def local_transforms(stage, frames):
    """{bone: (rotations xyzw (n, 4), translations (n, 3))} relative to the parent bone, from the finished pose of every frame.

    Helpers that the engine or the model moves are written as ordinary curves, so a player needs no drivers or constraints.
    """
    order, bones = stage.pkg.order, stage.pkg.bones
    q, t = {n: [] for n in order}, {n: [] for n in order}
    worst = 0.0
    for f in frames:
        P = stage.pose(f)
        for n in order:
            p = bones[n].parent
            L = P[n] if p is None else np.linalg.inv(P[p]) @ P[n]
            R = L[:3, :3]
            worst = max(worst, float(np.abs(R.T @ R - np.eye(3)).max()))
            if p is None:
                L = np.vstack([np.column_stack([C @ R, C @ L[:3, 3]]), [0, 0, 0, 1]])
            q[n].append(xyzw(L[:3, :3]))
            t[n].append(L[:3, 3])
    if worst > 1e-3:
        raise ValueError(f"a bone is stretched or sheared ({worst:.4f}); the export stores turns and shifts only")
    return {n: (continuous(q[n]), np.array(t[n])) for n in order}


def equipment_parts(path):
    z = np.load(path, allow_pickle=False)
    return [{**m, "P": z[f"m{i}_P"].astype(float), "N": z[f"m{i}_N"].astype(float), "T": z[f"m{i}_T"]} for i, m in enumerate(json.loads(str(z["materials"])))]


def solid_parts(solid):
    P, T = solid.mesh(32)
    Q = P[T].reshape(-1, 3)
    N = np.repeat(mo.face_normals(P, T), 3, axis=0)
    return [{"name": "dumbbell", "colour": (.05, .05, .055), "roughness": .6, "metallic": 0.0, "P": Q, "N": N, "T": np.arange(len(Q)).reshape(-1, 3)}]


def picture_of(m, file):
    """(picture bytes, picture coordinates of every triangle corner). ``file``: a picture, or a sheet (json) with one box per material of the mesh."""
    uv = m.uv[m.tri_loops]
    if Path(file).suffix != ".json":
        return Path(file).read_bytes(), uv
    q = json.loads(Path(file).read_text())
    box, mat = np.asarray(q["boxes"], float), m.poly_mat[m.tri_poly]
    if mat.max() >= len(box):
        raise ValueError(f"{m.name}: the sheet has {len(box)} pictures, the mesh uses material {mat.max()}")
    if uv.min() < -1e-6 or uv.max() > 1 + 1e-6:
        raise ValueError(f"{m.name}: picture coordinates outside the picture cannot be put on a sheet")
    b = box[mat][:, None]
    return (Path(file).parent / q["picture"]).read_bytes(), b[..., :2] + uv * b[..., 2:]


def export_case(case, path, textures=None, equipment=None, fps=20.0, name=None):
    """Write ``case`` (which must have its played form) to ``path``. ``textures``: {mesh name: picture or sheet (json)}; ``equipment``: real mesh (npz)."""
    refuse(case.motion, "the export")
    st = case.stage
    if st.runtime is None:
        raise ValueError("build the played form first (tools/build_runtime.py)")
    G, frames = Glb(), range(st.n)
    skin, ids = G.skeleton(st.pkg)
    G.j["asset"]["extras"] = {"title": name or case.label, "version": case.version, "status": "DRAFT", "note": "not approved; for review only", "fps": fps, "frames": st.n}
    rec, weights = [], []
    for r in st.runtime.meshes.values():
        m = st.pkg.mesh(r.name)
        colour, rough = SKIN.get(r.role, SKIN["garment"])
        pic, uv = (textures or {}).get(r.name), None
        if pic and m.uv is not None:
            data, uv = picture_of(m, pic)
            mat = G.material(r.name, (1, 1, 1), rough, image=data, mime="image/png" if data[:4] == b"\x89PNG" else "image/jpeg")
        else:
            mat = G.material(r.name, colour, rough)
        keep = st.visible_tris() if r.name == st.body.name else None
        node, q = G.skinned_mesh(r, skin, mat, keep, uv)
        q["shape_curves"] = r.curve.shape[1]
        rec.append(q)
        weights.append((node, r.curve))
    parts = equipment_parts(equipment) if equipment else None
    dumb = {}
    for s in case.solids:
        P = parts or solid_parts(case.solids[s])
        top = G.node(name=f"HGPT_Dumbbell_{s}", children=[], translation=[0.0, 0.0, 0.0], rotation=[0.0, 0.0, 0.0, 1.0])
        G.j["scenes"][0]["nodes"].append(top)
        for p in P:
            if "mesh" not in p:
                mat = G.material(p["name"], p["colour"], p["roughness"], p["metallic"])
                p["mesh"] = G.rigid_mesh("Dumbbell_" + p["name"], p["P"] @ C, p["N"] @ C, p["T"], mat)      # local frame is kept: C undone here
            G.j["nodes"][top]["children"].append(G.node(name=f"HGPT_Dumbbell_{s}_{p['name']}", mesh=p["mesh"]))
        dumb[s] = top
    if getattr(case, "support", None):
        P, T = case.bench()
        Q = P[T].reshape(-1, 3)
        mesh = G.rigid_mesh("Bench", Q, np.repeat(mo.face_normals(P, T), 3, axis=0), np.arange(len(Q)).reshape(-1, 3), G.material("bench", (.05, .05, .055), .7, 0.0))
        G.j["scenes"][0]["nodes"].append(G.node(name="HGPT_Bench", mesh=mesh))
    G.animation("press", np.arange(st.n) / fps)
    for n, (q, t) in local_transforms(st, frames).items():
        rest = G.j["nodes"][ids[n]]
        if np.abs(q - np.array(rest["rotation"]) * np.sign(q[0] @ np.array(rest["rotation"]))).max() > 1e-6:
            G.channel(ids[n], "rotation", q)
        if np.abs(t - np.array(rest["translation"])).max() > 1e-7:
            G.channel(ids[n], "translation", t)
    for s, top in dumb.items():
        E = [equipment_pose(case.motion["equipment"][s], f) for f in frames]
        G.channel(top, "translation", np.array([C @ c for c, _ in E]))
        G.channel(top, "rotation", continuous([xyzw(C @ R) for _, R in E]))
    for node, w in weights:
        if w.shape[1]:
            G.channel(node, "weights", w)
    size = G.write(path)
    return {"format": "hgpt.export/1", "title": case.label, "version": case.version, "status": "DRAFT", "bytes": size, "fps": fps, "frames": st.n, "duration_s": round((st.n - 1) / fps, 4), "bones": len(ids), "meshes": rec}
