"""Is the file, and what a player shows from it, still the animation that was made and verified?

``shown`` is anything with ``surfaces(t)`` and ``bones(t)`` like :class:`~hgpt_engine.player.GlbPlayer`: the file read back in Python, or what
the real viewer computed in a browser. Vertices are compared by their source number, never by the nearest point, so a wrong order cannot
look like a small error. Every frame and every half-way moment is compared; at half-way moments the reference is the pose between
the two frames.
"""
from __future__ import annotations

import hashlib

import numpy as np

from . import meshops as mo
from .checks import CheckList
from .coverage import FULL, Coverage, frame_list
from .equipment_checks import equipment_pose

POSITION_MM = (1.0, 5.0)              # unchanged from v0.2
NORMAL_DEG = (3.0, 10.0)              # 99th percentile, provisional
BONE_MM, BONE_DEG = (0.1, 1.0), (0.1, 1.0)
TIME_MS = (1.0, 10.0)


def vertex_map(shown, case):
    """What became of every source vertex, per mesh; raises nothing, reports everything."""
    st, out = case.stage, {}
    for d in shown.surfaces(0.0):
        if d["vid"] is None or d["name"] not in {m.name for m in st.pkg.meshes}:
            continue
        m, v = st.pkg.mesh(d["name"]), d["vid"]
        T = m.tris[st.visible_tris()] if m is st.body else m.tris
        want, have = np.sort(np.sort(T, axis=1), axis=0), np.sort(np.sort(v[d["T"]], axis=1), axis=0)
        used = np.unique(v)
        copies = np.bincount(v, minlength=m.n)
        out[d["name"]] = {"source_vertices": m.n, "exported_vertices": len(v), "source_vertices_present": len(used), "numbers_out_of_range": int(((v < 0) | (v >= m.n)).sum()),
                          "vertices_with_copies": int((copies > 1).sum()), "triangles_expected": len(T), "triangles_present": len(have),
                          "triangles_identical": bool(want.shape == have.shape and (want == have).all())}
    return out


def _normals():
    """Surface directions, worked out once for a surface that returns (the same to a billionth of a metre: both repetitions, up and down)."""
    kept = {}

    def f(name, X, tris):
        k = (name, hashlib.blake2b(np.round(X * 1e9).astype(np.int64).tobytes(), digest_size=16).digest())
        if k not in kept:
            kept[k] = mo.vertex_normals(X, tris)
        return kept[k]
    return f


def cut_off(player):
    """{mesh: (lowest strength, highest strength, mm)}: how far the surface would be off in a program that limits shape strengths to 0..1."""
    out = {}
    for d in player.meshes:
        W = [v for node, path, _, v, _ in player.curves if path == "weights" and node == d["node"]]
        if W and d["shapes"]:
            w = np.concatenate(W)
            off = np.unique(np.clip(w, 0, 1) - w, axis=0)
            V = np.stack([p for p, _ in d["shapes"]])
            mm = max((np.linalg.norm(np.tensordot(q, V, axes=(0, 0)), axis=1).max() * 1000 for q in off if np.abs(q).max() > 1e-6), default=0.0)
            out[d["name"]] = (float(w.min()), float(w.max()), float(mm))
    return out


def check_export(case, shown, mode=FULL, step=4, subframes=1, fps=20.0, stage_name="exported file", version="", reference=None):
    """(CheckList, series). ``reference(t, mesh)``: the geometry to compare with; by default the engine's played form."""
    st, normals = case.stage, _normals()
    cl = CheckList("export", st.pkg.meta["name"], version or case.version)
    times = [float(t) for t in frame_list(st.n, mode, step)]
    if mode == FULL and subframes:
        times = sorted(times + [f + 0.5 for f in range(st.n - 1)])
    whole = sum(t.is_integer() for t in times)
    vm = vertex_map(shown, case)
    names = [m.name for m in [st.body] + case.others]
    err, turn, extra = {n: [] for n in names}, {n: [] for n in names}, []
    bone, spin, dumb, dspin = [], [], [], []
    seen = {n: 0 for n in names}
    for t in times:
        S = {}
        for d in shown.surfaces(t / fps):
            if d["vid"] is not None:
                S.setdefault(d["name"], []).append(d)
        for n in names:
            m = st.pkg.mesh(n)
            X = st.positions(t, m) if reference is None else np.asarray(reference(t, n), float)
            e, a = [np.inf], [180.0]
            if n in S:
                d = S[n][0]
                ok = (d["vid"] >= 0) & (d["vid"] < len(X))
                e = np.where(ok, np.linalg.norm(d["P"] - X[np.where(ok, d["vid"], 0)], axis=1), np.inf) * 1000
                seen[n] = len(d["vid"])
                if d["N"] is not None:
                    a = mo.angle_deg(d["N"], normals(n, X, m.tris)[np.where(ok, d["vid"], 0)])
            err[n].append(float(np.max(e)))
            turn[n].append(float(np.percentile(a, 99)))
        P, B = st.pose(t), shown.bones(t / fps)
        b = [np.linalg.norm(P[k][:3, 3] - B[k][:3, 3]) * 1000 if k in B else np.inf for k in P]
        r = [np.degrees(np.arccos(np.clip((np.trace(P[k][:3, :3].T @ B[k][:3, :3]) - 1) / 2, -1, 1))) if k in B else 180.0 for k in P]
        bone.append(max(b))
        spin.append(max(r))
        dd, dr = [], []
        for s in case.solids:
            c, R = equipment_pose(case.motion["equipment"][s], t)
            Q = B.get(f"HGPT_Dumbbell_{s}")
            dd.append(np.inf if Q is None else np.linalg.norm(Q[:3, 3] - c) * 1000)
            dr.append(180.0 if Q is None else np.degrees(np.arccos(np.clip((np.trace(R.T @ Q[:3, :3]) - 1) / 2, -1, 1))))
        dumb.append(max(dd, default=0.0))
        dspin.append(max(dr, default=0.0))
    cov = lambda n: Coverage(mode, {"frames": (whole, st.n), "exported vertices": (seen[n], vm.get(n, {}).get("exported_vertices", 0))}, subframes=len(times) - whole)
    every = Coverage(mode, {"frames": (whole, st.n), "bones": (len(st.pkg.order), len(st.pkg.order))}, subframes=len(times) - whole)
    role = {"body": "whole body", "garment": "clothing", "footwear": "shoes", "hair": "hair"}
    for n in names:
        q = vm.get(n)
        good = q is not None and q["triangles_identical"] and not q["numbers_out_of_range"]
        cl.add("export.vertex_map", f"Every vertex is accounted for: {n}", "ok" if good else "fail", cov(n), region=role[st.pkg.mesh(n).role], value=None if q is None else q["triangles_present"], unit="triangles",
               expected=str(q["triangles_expected"]) if q else "present", problem="triangles are missing, added or wired to the wrong vertices", layer=stage_name,
               note="" if q is None else f"{q['source_vertices']} source vertices, {q['exported_vertices']} in the file, {q['vertices_with_copies']} doubled at texture seams, "
                                          f"{q['source_vertices'] - q['source_vertices_present']} left out under clothes")
        cl.series("export.positions", f"Shape matches in every frame: {n}", err[n], *POSITION_MM, cov(n), frames=times, unit="mm", region=role[st.pkg.mesh(n).role], problem="the shown surface differs from the verified one", layer=stage_name)
        cl.series("export.normals", f"Light falls on it as it should: {n}", turn[n], *NORMAL_DEG, cov(n), frames=times, unit="deg", region=role[st.pkg.mesh(n).role], problem="surface directions are wrong, so it looks faceted or wrongly lit",
                  layer=stage_name, provisional=True, note="99th percentile of the angle between the shown and the true surface direction")
    cl.series("export.joints", "Joints are in the right place", bone, *BONE_MM, every, frames=times, unit="mm", region="skeleton", problem="a bone is displaced", layer=stage_name)
    cl.series("export.joint_turns", "Joints are turned the right way", spin, *BONE_DEG, every, frames=times, unit="deg", region="skeleton", problem="a bone is turned wrongly", layer=stage_name)
    if case.solids:
        cl.series("export.equipment", "Dumbbells are in the right place", dumb, *BONE_MM, every, frames=times, unit="mm", region="dumbbells", problem="a dumbbell is early, late or displaced", layer=stage_name)
        cl.series("export.equipment_turns", "Dumbbells are turned the right way", dspin, *BONE_DEG, every, frames=times, unit="deg", region="dumbbells", problem="a dumbbell is turned wrongly", layer=stage_name)
    cut = cut_off(shown) if hasattr(shown, "curves") else {}
    for n, (lo, hi, mm) in cut.items():
        cl.add("export.shape_range", f"Shape strengths stay between 0 and 1: {n}", "fail" if mm > POSITION_MM[1] else ("warn" if mm > POSITION_MM[0] else "ok"), every, value=mm, unit="mm off where strengths are cut off", expected=f"up to {POSITION_MM[0]:g}",
               problem="programs that cut off shape strengths outside 0 to 1 (Blender's importer, some game engines) would show a wrong shape", layer=stage_name, note=f"strengths from {lo:.3f} to {hi:.3f}")
    late = abs(shown.duration - (st.n - 1) / fps) * 1000
    cl.add("export.duration", "The exercise lasts as long as planned", "fail" if late > TIME_MS[1] else ("warn" if late > TIME_MS[0] else "ok"), every, value=late, unit="ms off", expected=f"up to {TIME_MS[0]:g}",
           problem="the exercise is too short or too long", layer=stage_name, note=f"{shown.duration:.3f} s, {st.n} frames at {fps:g} per second")
    return cl, {"times": times, "position_mm": err, "normal_deg_p99": turn, "joint_mm": bone, "joint_deg": spin, "equipment_mm": dumb, "equipment_deg": dspin, "vertex_map": vm}
